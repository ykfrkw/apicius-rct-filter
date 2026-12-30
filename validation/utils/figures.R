#1. Copyright statement -----
# (c) 2026 Yuki Furukawa. Apache-2.0.

#2. Author -----
# Author: Yuki Furukawa
# Date: 2026-12-30

#3. File description -----
# Purpose: Draw the ROC curves of Figures 1 and 2: the upper part large, the full range as inset.
# Inputs:  Records of the six datasets.
# Outputs: Functions and constants only.
# Depends: utils/{accuracy,six_datasets}.R, ggplot2 (tidyverse), patchwork, ragg.

#4. Constants -----
INK <- "#1f1f1d"
MUTED <- "#66655f"
GRID <- "#e4e3de"
BLUE <- "#257de0"
GREEN <- "#1b8a5a"
CURVE_NAME <- "Jev 1.16.0"
CUTOFF_NAME <- "Jev 1.16.0, cutoff 0.12"
# In the order of the legend, which is filled column by column.
SERIES <- tibble(
  name = c(
    CURVE_NAME, CUTOFF_NAME, "Cochrane balanced filter", "PubMed RCT tag",
    "Cochrane high-sensitivity filter"
  ),
  method = c(NA, "jev", "balanced", "tag", "high"),
  colour = c(BLUE, BLUE, INK, GREEN, MUTED),
  shape = c(NA, 21, 22, 23, 24),
  size = c(NA, 4.6, 4.2, 4.2, 4.2),
  line_type = c("solid", "blank", "blank", "blank", "blank")
)
# The axis starts at 80% because the PubMed tag has a sensitivity of 84% in the six datasets.
SENSITIVITY_RANGE <- c(80, 100.4)
# The inset box starts and ends on gridlines of the main panel, so it cuts none of them short.
INSET_TOP <- 96
INSET_BOTTOM <- 80.3
BASE_TEXT_SIZE <- 15
FIGURE_WIDTH_INCHES <- 12
FIGURE_HEIGHT_INCHES <- 6.8
FIGURE_DPI <- 220
FIGURES <- list(
  "figure1.png" = list(
    groups = SIX_GROUPS,
    panels = list(
      "Six" = list(title = "A  Six datasets", largest = 25, inset_left = 10),
      "Four" = list(title = "B  Four datasets, without CREAT", largest = 45, inset_left = 20)
    )
  ),
  "figure2.png" = list(
    groups = EXTERNAL_GROUPS,
    panels = list(
      "Four external" = list(title = "A  Four external datasets", largest = 25, inset_left = 10),
      "Two external" = list(
        title = "B  Two external datasets, without CREAT", largest = 45, inset_left = 20
      )
    )
  )
)

#5. Function definitions -----
# False-positive rate and sensitivity, in percent.
locate <- function(records, keeps) {
  rates <- measure_rates(records, keeps)
  tibble(
    false_positive = 100 - 100 * rates[["specificity"]],
    sensitivity = 100 * rates[["sensitivity"]]
  )
}

trace_curve <- function(records) {
  map(ALL_CUTOFFS, \(cutoff) locate(records, keeps_by_score("1.16", cutoff))) %>%
    bind_rows() %>%
    add_row(false_positive = 0, sensitivity = 0) %>%
    mutate(series = CURVE_NAME)
}

mark_methods <- function(records, keys) {
  shown <- SERIES %>% filter(method %in% keys)
  map2(shown$method, shown$name, function(key, name) {
    locate(records, METHODS[[key]]$keeps) %>% mutate(series = name)
  }) %>%
    bind_rows()
}

series_values <- function(column) set_names(SERIES[[column]], SERIES$name)

# Both panels carry every series in their scales, so that patchwork merges the two legends.
add_series_scales <- function(panel_plot) {
  legend <- guide_legend(
    ncol = 3, byrow = FALSE,
    override.aes = list(
      shape = SERIES$shape, size = replace_na(SERIES$size, 0), linetype = SERIES$line_type,
      fill = SERIES$colour, alpha = 1
    )
  )
  panel_plot +
    scale_colour_manual(
      values = series_values("colour"), limits = SERIES$name, name = NULL, guide = legend
    )
}

draw_inset <- function(curve) {
  ggplot(curve, aes(x = false_positive, y = sensitivity)) +
    annotate("segment", x = 0, y = 0, xend = 100, yend = 100, colour = GRID, linewidth = 0.5) +
    geom_path(colour = BLUE, linewidth = 0.9) +
    scale_x_continuous(breaks = c(0, 100)) +
    scale_y_continuous(breaks = c(0, 100)) +
    coord_cartesian(xlim = c(0, 100), ylim = c(0, 101), expand = FALSE, clip = "off") +
    labs(title = "Full range", x = NULL, y = NULL) +
    theme_classic(base_size = 13, base_family = "Arial") +
    theme(
      plot.title = element_text(size = 14, colour = MUTED, hjust = 0.5),
      axis.text = element_text(size = 13, colour = MUTED),
      axis.ticks = element_blank(),
      axis.line = element_line(linewidth = 0.3),
      axis.text.x = element_text(margin = margin(t = 5)),
      axis.text.y = element_text(margin = margin(r = 6)),
      plot.background = element_rect(fill = "white", colour = GRID),
      plot.margin = margin(t = 2, r = 14, b = 2, l = 2)
    )
}

place_inset <- function(curve, left, right) {
  annotation_custom(
    ggplotGrob(draw_inset(curve)),
    xmin = left, xmax = right, ymin = INSET_BOTTOM, ymax = INSET_TOP
  )
}

panel_theme <- function() {
  theme_classic(base_size = BASE_TEXT_SIZE, base_family = "Arial") +
    theme(
      plot.title = element_text(size = 16, colour = INK),
      plot.title.position = "panel",
      panel.grid.major = element_line(colour = GRID, linewidth = 0.3),
      axis.text = element_text(size = BASE_TEXT_SIZE, colour = MUTED),
      axis.ticks = element_blank(),
      axis.line = element_line(linewidth = 0.3),
      legend.text = element_text(size = 14),
      legend.key.width = grid::unit(1.6, "cm"),
      plot.margin = margin(t = 10, r = 16, b = 6, l = 6)
    )
}

draw_panel <- function(records, cohorts, title, largest, inset_left) {
  in_group <- records %>% filter(cohort %in% cohorts)
  curve <- trace_curve(in_group)
  marks <- mark_methods(in_group, c("jev", "tag", comparator_keys(cohorts)))
  marks_by_shape <- marks %>% left_join(SERIES, by = c("series" = "name"))
  panel_plot <- ggplot(mapping = aes(x = false_positive, y = sensitivity, colour = series)) +
    geom_path(data = curve, linewidth = 0.9, show.legend = TRUE) +
    # Points are filled with their series colour and ringed in white, so they stand off the curve.
    geom_point(
      data = marks_by_shape, colour = "white", fill = marks_by_shape$colour,
      shape = marks_by_shape$shape, size = marks_by_shape$size, stroke = 0.7
    ) +
    geom_point(data = marks, alpha = 0, show.legend = TRUE) +
    place_inset(curve, inset_left, largest) +
    scale_y_continuous(breaks = seq(SENSITIVITY_RANGE[[1]], 100, by = 4)) +
    coord_cartesian(
      xlim = c(0, largest), ylim = SENSITIVITY_RANGE, expand = FALSE, clip = "on"
    ) +
    labs(title = title, x = "1 \u2212 specificity (%)", y = "Sensitivity (%)") +
    panel_theme()
  add_series_scales(panel_plot)
}

# The device is opened first, so that text is measured with the fonts it draws with.
draw_figure <- function(records, file_name) {
  layout <- FIGURES[[file_name]]
  ragg::agg_png(
    filename = here::here("figures", file_name), width = FIGURE_WIDTH_INCHES,
    height = FIGURE_HEIGHT_INCHES, units = "in", res = FIGURE_DPI, background = "white"
  )
  on.exit(grDevices::dev.off())
  panels <- imap(layout$panels, function(panel, group) {
    draw_panel(
      records, layout$groups[[group]], panel$title, panel$largest, panel$inset_left
    )
  })
  # The shared legend gets its own row above both panel titles.
  figure <- patchwork::guide_area() + panels[[1]] + panels[[2]] +
    patchwork::plot_layout(design = "AA\nBC", heights = c(0.14, 1), guides = "collect")
  print(figure)
}
