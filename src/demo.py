"""Try the app without the dataset: python -m src.demo  (then open http://localhost:8000)

Makes up creators and posts, trains a small model on them with the real training code, and starts the real app.
Every creator and number is invented, and the page says so. Nothing is written except approvals_demo.sqlite3."""
import numpy as np
import pandas as pd

AS_OF, CREATORS = "2019-06-01", 60
TITLES = {"skincare": "My skincare routine", "sunscreen": "Best sunscreen for summer", "college_student": "College dorm morning",
          "budget": "Affordable drugstore finds", None: "Weekly vlog"}


def invent(seed=0):
    """Posts and weekly subscriber counts in the shape of the real dataset, for made-up creators."""
    rng, posts, subs = np.random.default_rng(seed), [], []
    weeks = pd.date_range("2016-01-04", AS_OF, freq="7D")
    for c in range(CREATORS):
        n, size, swing = int(rng.integers(40, 160)), np.exp(rng.uniform(8.5, 13)), rng.uniform(.25, .9)
        days = np.sort(rng.choice(np.arange(1180), n, replace=False))
        taste = rng.dirichlet(np.ones(len(TITLES)) * .7)
        views = size * rng.uniform(.1, .6) * np.exp(rng.normal(0, swing, n))
        posts.append(pd.DataFrame({"channel_id": f"demo{c}", "display_id": [f"{c}_{i}" for i in range(n)],
                                   "upload_date": (pd.Timestamp("2016-03-01") + pd.to_timedelta(days, "D")).astype(str),
                                   "view_count": views.round(), "like_count": (views * rng.uniform(.01, .08)).round(),
                                   "duration": rng.integers(60, 1500, n).astype(float),
                                   "title": rng.choice(list(TITLES.values()), n, p=taste), "tags": ""}))
        growth = np.cumsum(rng.gamma(4, 1, len(weeks)))
        subs.append(pd.DataFrame({"channel": f"demo{c}", "datetime": weeks, "subs": size * (.3 + .7 * growth / growth[-1])}))
    return pd.concat(posts), pd.concat(subs)


def context() -> dict:
    from src.data import features as F
    from src.model.predict import predict, scale
    from src.model.train import fit
    from src.planning.decide import snapshot
    v, s = invent()
    f = F.build(v, s).sort_values("upload_date")
    old, new = f.iloc[:int(.8 * len(f))], f.iloc[int(.8 * len(f)):]
    model = fit(old, max_iter=60)
    q = float(np.quantile(np.abs(new.y - predict(new, model, 1.0).y_hat) / scale(new), .8))
    snap, trend = snapshot(F.prepare(v), s, AS_OF)
    return {"snap": snap, "model": model, "q": q, "demo": True,
            "meta": {"as_of": AS_OF, "trend": trend, "data_source": "invented for this demo, not real creators", "platform": "none (demo)"}}


if __name__ == "__main__":
    import uvicorn

    from src.api.app import create_app
    print("Inventing creators and training a small model on them. This takes a few seconds.")
    app = create_app(context(), db_path="approvals_demo.sqlite3")
    print("Ready: open http://localhost:8000 (Ctrl+C stops it)")
    uvicorn.run(app, port=8000, log_level="warning")
