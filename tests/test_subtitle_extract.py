"""Tests for DLNAProtocol._extract_sub_url – subtitle extraction from DIDL-Lite metadata."""
import pytest
from lxml import etree
from macast.protocol import DLNAProtocol


def _parse(xml_string: str):
    return etree.fromstring(xml_string.encode())


# ---- Samsung sec:CaptionInfoEx -------------------------------------------------

SEC_CAPTION_EX = """\
<DIDL-Lite xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/"
           xmlns:dc="http://purl.org/dc/elements/1.1/"
           xmlns:upnp="urn:schemas-upnp-org:metadata-1-0/upnp/"
           xmlns:sec="http://www.sec.co.kr/">
  <item id="0" parentID="-1" restricted="1">
    <dc:title>Test Video</dc:title>
    <upnp:class>object.item.videoItem</upnp:class>
    <res protocolInfo="http-get:*:video/mp4:DLNA.ORG_OP=01;DLNA.ORG_CI=0">
      http://192.168.1.100/video.mp4
    </res>
    <sec:CaptionInfoEx sec:type="srt">
      http://192.168.1.100/subtitle.srt
    </sec:CaptionInfoEx>
  </item>
</DIDL-Lite>
"""


def test_sec_caption_info_ex():
    meta = _parse(SEC_CAPTION_EX)
    result = DLNAProtocol._extract_sub_url(meta)
    assert result is not None
    url, title = result
    assert url == "http://192.168.1.100/subtitle.srt"
    assert title == "srt"


# ---- Samsung sec:CaptionInfo (older variant) ----------------------------------

SEC_CAPTION = """\
<DIDL-Lite xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/"
           xmlns:dc="http://purl.org/dc/elements/1.1/"
           xmlns:sec="http://www.sec.co.kr/">
  <item id="0" parentID="-1" restricted="1">
    <dc:title>Test</dc:title>
    <sec:CaptionInfo sec:type="srt" captionInfoType="srt">
      http://10.0.0.5/sub.ass
    </sec:CaptionInfo>
  </item>
</DIDL-Lite>
"""


def test_sec_caption_info():
    meta = _parse(SEC_CAPTION)
    result = DLNAProtocol._extract_sub_url(meta)
    assert result is not None
    url, title = result
    assert url == "http://10.0.0.5/sub.ass"


# ---- UPnP captionInfo (ContentDirectory:3+) -----------------------------------

UPNP_CAPTION = """\
<DIDL-Lite xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/"
           xmlns:dc="http://purl.org/dc/elements/1.1/"
           xmlns:upnp="urn:schemas-upnp-org:metadata-1-0/upnp/">
  <item id="0" parentID="-1" restricted="1">
    <dc:title>Test</dc:title>
    <upnp:captionInfo type="srt" lang="en">
      http://192.168.1.50/movie.srt
    </upnp:captionInfo>
  </item>
</DIDL-Lite>
"""


def test_upnp_caption_info():
    meta = _parse(UPNP_CAPTION)
    result = DLNAProtocol._extract_sub_url(meta)
    assert result is not None
    url, title = result
    assert url == "http://192.168.1.50/movie.srt"
    assert title == "srt"


# ---- res element with subtitle MIME type --------------------------------------

RES_SUBTITLE = """\
<DIDL-Lite xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/"
           xmlns:dc="http://purl.org/dc/elements/1.1/"
           xmlns:upnp="urn:schemas-upnp-org:metadata-1-0/upnp/">
  <item id="0" parentID="-1" restricted="1">
    <dc:title>Test</dc:title>
    <upnp:class>object.item.videoItem</upnp:class>
    <res protocolInfo="http-get:*:video/mp4:*">http://host/video.mp4</res>
    <res protocolInfo="http-get:*:text/srt:*" xml:lang="zh">http://host/sub_zh.srt</res>
  </item>
</DIDL-Lite>
"""


def test_res_subtitle_mime():
    meta = _parse(RES_SUBTITLE)
    result = DLNAProtocol._extract_sub_url(meta)
    assert result is not None
    url, title = result
    assert url == "http://host/sub_zh.srt"
    assert title == "zh"


# ---- No subtitle metadata → returns None --------------------------------------

NO_SUBTITLE = """\
<DIDL-Lite xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/"
           xmlns:dc="http://purl.org/dc/elements/1.1/"
           xmlns:upnp="urn:schemas-upnp-org:metadata-1-0/upnp/">
  <item id="0" parentID="-1" restricted="1">
    <dc:title>Just a Video</dc:title>
    <upnp:class>object.item.videoItem</upnp:class>
    <res protocolInfo="http-get:*:video/mp4:*">http://host/video.mp4</res>
  </item>
</DIDL-Lite>
"""


def test_no_subtitle():
    meta = _parse(NO_SUBTITLE)
    assert DLNAProtocol._extract_sub_url(meta) is None


# ---- Empty / malformed metadata elements should not crash ---------------------

EMPTY_ITEM = """\
<DIDL-Lite xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/"
           xmlns:dc="http://purl.org/dc/elements/1.1/">
  <item id="0" parentID="-1" restricted="1">
    <dc:title>Empty</dc:title>
  </item>
</DIDL-Lite>
"""


def test_empty_item():
    meta = _parse(EMPTY_ITEM)
    assert DLNAProtocol._extract_sub_url(meta) is None


# ---- CaptionInfoEx with empty text should be skipped --------------------------

EMPTY_CAPTION = """\
<DIDL-Lite xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/"
           xmlns:dc="http://purl.org/dc/elements/1.1/"
           xmlns:sec="http://www.sec.co.kr/">
  <item id="0" parentID="-1" restricted="1">
    <dc:title>Test</dc:title>
    <sec:CaptionInfoEx sec:type="srt">   </sec:CaptionInfoEx>
  </item>
</DIDL-Lite>
"""


def test_empty_caption_skipped():
    meta = _parse(EMPTY_CAPTION)
    assert DLNAProtocol._extract_sub_url(meta) is None


# ---- Multiple subtitle res elements – first one wins -------------------------

MULTI_SUB = """\
<DIDL-Lite xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/"
           xmlns:dc="http://purl.org/dc/elements/1.1/">
  <item id="0" parentID="-1" restricted="1">
    <dc:title>Test</dc:title>
    <res protocolInfo="http-get:*:text/srt:*">http://host/en.srt</res>
    <res protocolInfo="http-get:*:text/ass:*">http://host/jp.ass</res>
  </item>
</DIDL-Lite>
"""


def test_first_subtitle_wins():
    meta = _parse(MULTI_SUB)
    result = DLNAProtocol._extract_sub_url(meta)
    assert result is not None
    url, _ = result
    assert url == "http://host/en.srt"


# ---- ASS subtitle MIME type ---------------------------------------------------

ASS_MIME = """\
<DIDL-Lite xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/"
           xmlns:dc="http://purl.org/dc/elements/1.1/">
  <item id="0" parentID="-1" restricted="1">
    <dc:title>Test</dc:title>
    <res protocolInfo="http-get:*:text/ass:DLNA.ORG_OP=00">http://host/anime.ass</res>
  </item>
</DIDL-Lite>
"""


def test_ass_mime():
    meta = _parse(ASS_MIME)
    result = DLNAProtocol._extract_sub_url(meta)
    assert result is not None
    url, _ = result
    assert url == "http://host/anime.ass"
