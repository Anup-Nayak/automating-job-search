from . import ats, github_list, hn, inbox, json_api, pagewatch, rss

FETCHERS = {
    "hn": hn.fetch,
    "ats": ats.fetch,
    "json_api": json_api.fetch,
    "rss": rss.fetch,
    "github_list": github_list.fetch,
    "pagewatch": pagewatch.fetch,
    "inbox": inbox.fetch,
}
