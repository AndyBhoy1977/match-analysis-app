"""Where the data lives: a private GitHub repository, or a local folder when testing.

Nothing about the team is kept in the public code. The password, token and repository name come from Streamlit secrets.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import io
import os
import time

import pandas as pd
import requests
import streamlit as st

API = "https://api.github.com/repos/{repo}/contents/{path}"


class StoreError(Exception):
    """A message that is safe to show on the page."""


class Missing(StoreError):
    pass


class Conflict(StoreError):
    pass


def secret(key: str) -> str:
    if os.environ.get(key):
        return os.environ[key]
    try:
        return str(st.secrets.get(key, "") or "")
    except Exception:  # no secrets file
        return ""


def ready() -> bool:
    return bool(secret("APP_PASSWORD") and (secret("DATA_DIR") or (secret("DATA_REPO") and secret("GITHUB_TOKEN"))))


def password_ok(typed: str) -> bool:
    good = secret("APP_PASSWORD")
    return bool(good) and hmac.compare_digest(typed.encode(), good.encode())


def _headers():
    return {"Authorization": f"Bearer {secret('GITHUB_TOKEN')}", "Accept": "application/vnd.github+json"}


@st.cache_data(ttl=30, show_spinner=False)
def _get(name: str) -> tuple[str, str]:
    """(text, version) of one file."""
    if secret("DATA_DIR"):
        try:
            with open(os.path.join(secret("DATA_DIR"), name), encoding="utf-8", newline="") as f:
                t = f.read()
        except FileNotFoundError:
            raise Missing(f"{name} wasn't found.") from None
        return t, hashlib.sha1(t.encode()).hexdigest()
    try:
        r = requests.get(API.format(repo=secret("DATA_REPO"), path=name), headers=_headers(), timeout=20)
    except requests.RequestException:
        raise StoreError("The data couldn't be reached. Check your connection and refresh the page.") from None
    if r.status_code in (401, 403):
        raise StoreError("The app isn't allowed to read the data. The access token may have expired.")
    if r.status_code == 404:
        raise Missing(f"{name} wasn't found. Check the DATA_REPO setting and the token's access.")
    if r.status_code != 200:
        raise StoreError("The data couldn't be loaded. Try again in a minute.")
    j = r.json()
    return base64.b64decode(j["content"]).decode("utf-8"), j["sha"]


def text(name: str) -> tuple[str, str]:
    return _get(name)


def table(name: str) -> tuple[pd.DataFrame, str]:
    t, v = _get(name)
    return pd.read_csv(io.StringIO(t), dtype=str), v


def optional(name: str) -> pd.DataFrame:
    """A table that may not exist yet. Empty if it doesn't."""
    try:
        return table(name)[0]
    except Missing:
        return pd.DataFrame()


def refresh():
    _get.clear()


def save(name: str, df: pd.DataFrame, version: str, message: str):
    """Save a table, but only if nobody else has saved it since `version` was read."""
    body = df.to_csv(index=False, lineterminator="\n")
    if secret("DATA_DIR"):
        _get.clear()
        if _get(name)[1] != version:
            raise Conflict("")
        with open(os.path.join(secret("DATA_DIR"), name), "w", encoding="utf-8", newline="") as f:
            f.write(body)
        _get.clear()
        return
    try:
        r = requests.put(API.format(repo=secret("DATA_REPO"), path=name), headers=_headers(), timeout=30,
                         json={"message": message, "sha": version, "content": base64.b64encode(body.encode()).decode()})
    except requests.RequestException:
        raise StoreError("The connection dropped while saving. Refresh to check whether your change went in.") from None
    _get.clear()
    if r.status_code in (409, 422):
        raise Conflict("")
    if r.status_code not in (200, 201):
        raise StoreError("Not saved. The access token may have expired, or it can't write to the data.")


def gate():
    """Stop here until the right password is typed. Nothing about the team is loaded before this passes."""
    if st.session_state.get("in"):
        return
    st.title("Match analysis")
    if not ready():
        st.info("This app isn't set up yet. The README explains which settings it needs.")
        st.stop()
    with st.form("login"):
        typed = st.text_input("Password", type="password")
        if st.form_submit_button("Open", type="primary"):
            if password_ok(typed):
                st.session_state["in"] = True
                st.rerun()
            time.sleep(1.5)
            st.error("That password isn't right.")
    st.stop()
