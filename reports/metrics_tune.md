Split: tune | rows: 200,479 | data: data/processed/features.parquet (md5 1247777ec351a003c54c9e70006b4fcb) | model code rev: e58560fdee81e60308483b6e88fecc86e7e18239 | q = 1.1606

## Point error

| method | mae_views | medae_views | mae_log_ratio |
|---|---|---|---|
| influencer_intel | 89,280.4400 | 2,300.5963 | 0.9152 |
| mean_last5 | 142,456.2093 | 4,462.6000 | 1.2047 |
| median10_base | 93,598.5577 | 2,535.5000 | 0.9528 |

## 80% range coverage

| group | bucket | n | coverage | mean_width |
|---|---|---|---|---|
| all | all | 200479 | 0.7912 | 191,196.2852 |
| history | 5-19 | 3908 | 0.7193 | 503,125.6406 |
| history | 20-99 | 35837 | 0.7790 | 195,818.0721 |
| history | 100+ | 160734 | 0.7956 | 182,581.7364 |
| volatility | low <0.3 | 44054 | 0.7981 | 60,753.7534 |
| volatility | mid 0.3-0.7 | 100675 | 0.7779 | 106,874.8955 |
| volatility | high >0.7 | 55750 | 0.8096 | 446,542.8540 |

LLM-guess baseline: reports/llm_baseline_tune.md. Plan backtest: reports/backtest.md.
