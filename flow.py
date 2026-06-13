from __future__ import print_function
from pprint import pprint
from riko.bado import coroutine
from riko.collections import SyncPipe, AsyncPipe

conf1 = {
    "attrs": [
        {"value": "www.google.com", "key": "link"},
        {"value": "google", "key": "title"},
        {"value": "empty", "key": "author"},
    ]
}

conf2 = {"rule": [{"find": "empty", "param": "first", "replace": "ABC"}]}


def pipe(test=False):
    stream = (
        SyncPipe("itembuilder", conf=conf1, test=test)
        .strreplace(conf=conf2, field="author", assign="author")
        .list
    )

    for i in stream:
        pprint(i)

    return stream


@coroutine
def async_pipe(reactor, test=False):
    stream = yield (
        AsyncPipe("itembuilder", conf=conf1, test=test)
        .strreplace(conf=conf2, field="author", assign="author")
        .list
    )

    for i in stream:
        pprint(i)
