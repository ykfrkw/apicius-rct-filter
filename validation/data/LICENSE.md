# Data license

The original numerical Jev benchmark outputs produced by this research project, comparator decisions, PubMed tag and indexing results, the author's decisions on labels and sampling weights are made available by Yuki Furukawa under the [Creative Commons Attribution 4.0 International license (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/). The results and figures in `validation/results/` and `validation/figures/` are made available under the same license. The [legal code](https://creativecommons.org/licenses/by/4.0/legalcode.en) governs this grant.

Suggested attribution: Yuki Furukawa, *APICIUS RCT Filter: validation data*, initial December 2026 snapshot, CC BY 4.0. Cite this repository/version, indicate modifications and cite the original datasets identified in [the README](../README.md).

The license applies only to independently produced contributions for which the project holds the relevant rights; it does not relicense the Jev model, third-party source datasets, bibliographic metadata or article abstracts. Bibliographic citation facts are retained with their sources. Reproduced abstracts, in `open_license_abstracts.csv`, carry the individual article license identified in each row (CC BY or CC0) and must retain the applicable attribution and license.

`label_changes.csv` shows the original labels of the records in it, in `label_before`. The CC BY 4.0 grant does not relicense them. The 32 thrombectomy labels in that file come from the dataset of Vallamchetla and Patel (https://doi.org/10.17632/2mnnrd7nwb.1), licensed [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/), and keep that license; the author changed 29 of them to non-RCT and 3 to RCT. The titles, abstracts and classifier decisions of that dataset, and its other labels, are not included as such.

Other original third-party labels are not distributed as such, although those of the 733 reassessed records can be inferred from the sampling weights, and many of the other thrombectomy labels from our scores together with the published results; the local reference reconstruction helper supports research under the original source terms. Code is provided to reproduce this evaluation; the data license does not change any separate software licensing or third-party service terms.

