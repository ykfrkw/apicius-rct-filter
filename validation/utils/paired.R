#1. Copyright statement -----
# (c) 2026 Yuki Furukawa. Apache-2.0.

#2. Author -----
# Author: Yuki Furukawa
# Date: 2026-12-30

#3. File description -----
# Purpose: Compare the sensitivity of two methods on the same records.
# Inputs:  Counts of RCT reports.
# Outputs: Functions and constants only.
# Depends: utils/accuracy.R.

#4. Constants -----
NONINFERIORITY_MARGIN <- 0.02
BISECTIONS <- 200
BOUND_OFFSET <- 1e-12

#5. Function definitions -----
# Score statistic of Tango (Stat Med 1998) for a paired difference `delta`.
score_statistic <- function(delta, first_only, second_only, total) {
  linear <- -first_only - second_only + (2 * total - first_only + second_only) * delta
  constant <- -second_only * delta * (1 - delta)
  discordance <- (sqrt(max(0, linear * linear - 8 * total * constant)) - linear) / (4 * total)
  variance <- total * (2 * discordance + delta * (1 - delta))
  gap <- first_only - second_only - total * delta
  if (abs(gap) < BOUND_OFFSET) {
    return(0)
  }
  if (variance <= 0) {
    return(sign(gap) * Inf)
  }
  gap / sqrt(variance)
}

# 95% score interval for the difference between paired proportions, first minus second.
tango_interval <- function(first_only, second_only, total) {
  solve_bound <- function(target, low, high) {
    for (step in seq_len(BISECTIONS)) {
      middle <- (low + high) / 2
      if (score_statistic(middle, first_only, second_only, total) > target) {
        low <- middle
      } else {
        high <- middle
      }
    }
    (low + high) / 2
  }
  estimate <- (first_only - second_only) / total
  c(
    solve_bound(Z_95, -1 + BOUND_OFFSET, estimate),
    solve_bound(-Z_95, estimate, 1 - BOUND_OFFSET)
  )
}

# The decision rule fixed before scoring.
# `best_lower_limit` is the lower limit had Jev missed no RCT.
judge_noninferiority <- function(interval, best_lower_limit, is_more_specific) {
  if (best_lower_limit <= -NONINFERIORITY_MARGIN) {
    return("inconclusive")
  }
  if (interval[[1]] > -NONINFERIORITY_MARGIN && is_more_specific) {
    return("at least as good")
  }
  "criterion not met"
}
