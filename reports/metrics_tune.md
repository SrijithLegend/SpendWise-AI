Split: tune | rows: 200,479 | data: data/processed/features.parquet (md5 1247777ec351a003c54c9e70006b4fcb) | model code rev: 5f8219238ca3c754d72b3900c3b2ebe8778d4f57-dirty | q = 2.8230

## Point error

| method | mae_views | medae_views | mae_log_ratio |
|---|---|---|---|
| influencer_intel | 89,280.4400 | 2,300.5963 | 0.9152 |
| mean_last5 | 142,456.2093 | 4,462.6000 | 1.2047 |
| median10_base | 93,598.5577 | 2,535.5000 | 0.9528 |

## 80% range coverage

| group | bucket | n | coverage | mean_width |
|---|---|---|---|---|
| all | all | 200479 | 0.7998 | 1,159,696.8263 |
| history | 5-19 | 3908 | 0.7684 | 18,714,760.6313 |
| history | 20-99 | 35837 | 0.8082 | 692,402.5766 |
| history | 100+ | 160734 | 0.7987 | 837,059.6411 |
| volatility | low <0.3 | 44054 | 0.6605 | 39,283.0264 |
| volatility | mid 0.3-0.7 | 100675 | 0.7933 | 128,047.5901 |
| volatility | high >0.7 | 55750 | 0.9216 | 3,908,037.5688 |

LLM-guess baseline: reports/llm_baseline_tune.md. Plan backtest: reports/backtest.md.
