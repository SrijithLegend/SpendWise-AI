# Where the forecast is stronger and weaker

Frozen model, Test posts (May to August 2019). Descriptive: made after the single Test run, and nothing was changed because of it.

Log error is the mean of |log((views + 1) / (forecast + 1))|. `difference` is model minus the creator's plain median, so below zero means the model is better. `diff_low` to `diff_high` is a 95% interval from 1,000 resamples of whole creators.

| group | posts | creators | model_log_error | median_log_error | difference | diff_low | diff_high | model_median_miss | median_median_miss | coverage | mean_width |
|---|---|---|---|---|---|---|---|---|---|---|---|
| all posts | 258435 | 10419 | 0.8604 | 0.8663 | -0.0059 | -0.0237 | 0.0225 | 1,798.5987 | 1,950.5000 | 0.7960 | 131,624.1719 |
| 5 to 19 past posts | 3015 | 525 | 1.2847 | 1.4451 | -0.1603 | -0.1984 | -0.1236 | 6,869.2718 | 8,555.5000 | 0.6899 | 463,202.7965 |
| 20 to 99 past posts | 33433 | 3723 | 0.9584 | 1.0070 | -0.0487 | -0.0596 | -0.0375 | 2,923.3475 | 3,378.0000 | 0.7756 | 197,197.3316 |
| 100 or more past posts | 221987 | 6791 | 0.8398 | 0.8372 | 0.0026 | -0.0176 | 0.0334 | 1,626.4378 | 1,748.5000 | 0.8005 | 117,244.8749 |
| steady creators | 74861 | 5800 | 0.7041 | 0.6566 | 0.0476 | -0.0004 | 0.1250 | 1,109.2602 | 1,091.5000 | 0.7800 | 63,247.3320 |
| in between | 131180 | 8643 | 0.8162 | 0.8316 | -0.0154 | -0.0202 | -0.0100 | 1,847.1115 | 1,961.7500 | 0.8007 | 106,501.4849 |
| volatile creators | 52394 | 4772 | 1.1942 | 1.2530 | -0.0588 | -0.0761 | -0.0360 | 3,524.5129 | 4,496.5000 | 0.8072 | 292,221.8106 |
| topic: skincare | 8136 | 1817 | 0.7074 | 0.7402 | -0.0328 | -0.0479 | -0.0208 | 2,694.3675 | 2,904.2500 | 0.8622 | 177,317.9611 |
| topic: sunscreen | 569 | 297 | 0.7511 | 0.8328 | -0.0817 | -0.2324 | 0.0029 | 3,424.5445 | 3,498.0000 | 0.8541 | 274,909.8680 |
| topic: college student | 5203 | 1632 | 0.8497 | 0.8387 | 0.0110 | -0.0326 | 0.0762 | 3,165.7949 | 3,527.0000 | 0.7967 | 334,990.1917 |
| topic: budget | 13736 | 2819 | 0.7130 | 0.7230 | -0.0100 | -0.0215 | 0.0044 | 2,650.4748 | 2,680.5000 | 0.8407 | 154,970.7697 |

# Do topic trends continue?

Share of posts on each topic in the next 4 weeks, forecast as 'no change' or as 'the last change repeats'. 27 planning dates before the Test period, 4 topics. Errors are in percentage points of share; `rose_next_4_weeks` is the percentage of cases where the share then rose.

| status | cases | rose_next_4_weeks | no_change_error | trend_continues_error |
|---|---|---|---|---|
| all | 108 | 49.0740 | 0.2060 | 0.3640 |
| falling | 19 | 42.1050 | 0.1090 | 0.1660 |
| flat | 68 | 45.5880 | 0.1440 | 0.2200 |
| rising | 21 | 66.6670 | 0.4940 | 1.0100 |
