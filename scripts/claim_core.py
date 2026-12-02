"""Shared claim vocabulary and state judgment, reused by Windows and macOS paths."""

# Windows client (canonical source, kept identical to the original script).
KEY_CLAIM = "立即领取"
KEY_CLAIMS = ("立即领取", "即领取")
KEY_DONES = ("今日已领", "今日已领取", "今日已签到", "已签到", "已领取")

# macOS client uses English labels in the same positions; keep Chinese words
# too so a zh-Hans macOS client works unchanged.
MAC_CLAIMS = KEY_CLAIMS + ("Claim", "Claim now")
MAC_DONES = KEY_DONES + ("Claimed today", "Claimed", "Already claimed")


def norm(s):
    return (s or "").replace(" ", "").replace("，", ",").strip()


def match_state(texts, claims=KEY_CLAIMS, dones=KEY_DONES, done_first=False):
    """Return ('claim'|'done'|None, matched_text).

    Windows judge() checks claim first; macOS needs done_first because
    "Claimed today" contains the substring "Claim".
    """
    texts = [norm(t) for t in texts if t]
    pairs = ((dones, "done"), (claims, "claim")) if done_first else ((claims, "claim"), (dones, "done"))
    for words, state in pairs:
        for word in words:
            w = norm(word).lower()
            for t in texts:
                if w in t.lower():
                    return state, word
    return None, None
