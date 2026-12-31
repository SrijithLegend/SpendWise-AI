"""Channel names for the codes, for use on this computer only: python -m src.data.names
Writes data/names.json, which Git ignores. Delete that file and restart the app to go back to codes."""
import json
import re
from pathlib import Path

import pandas as pd

from src.planning.decide import aliases

OUT = Path("data/names.json")
COMMAND = re.compile(r"(\s*(?:why (?:not|didn'?t you (?:pick|choose|buy))|remove|drop|exclude|include|add)\s+)(.+?)([\s.!?]*)", re.I)


def build(videos="data/interim/videos.parquet", channels="data/raw/df_channels_en.tsv.gz", out=OUT):
    codes = aliases(pd.read_parquet(videos, columns=["channel_id"]).channel_id)
    names = pd.read_csv(channels, sep="\t", usecols=["channel", "name_cc"]).dropna().set_index("channel").name_cc
    found = {code: " ".join(str(names[i]).split()) for i, code in codes.items() if i in names.index}
    out.write_text(json.dumps(found, ensure_ascii=False), encoding="utf-8")
    print(f"{len(found)} of {len(codes)} codes have a name. Restart the app to see them.")


def coded(message: str, names: dict, shown) -> str:
    """Swap creator names for codes before anything reads the message, so names never reach the AI service.
    A whole command ("remove NAME") may use any name; elsewhere only creators in the plan count."""
    same = lambda s: " ".join(s.split()).casefold()
    if m := COMMAND.fullmatch(message):
        order = [*shown, *names]  # someone in the plan wins when two channels share a name
        code = next((a for a in order if a in names and same(names[a]) == same(m[2])), None)
        if code:
            return m[1] + code + m[3]
    # ponytail: names under 4 letters are only understood in whole commands, or "me" and "diy" would match ordinary words
    for a in sorted((a for a in shown if len(names.get(a, "")) > 3), key=lambda a: -len(names[a])):
        message = re.sub(rf"(?<!\w){re.escape(names[a])}(?!\w)", a, message, flags=re.I)
    return message


if __name__ == "__main__":
    build()
