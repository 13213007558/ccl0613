#!/usr/bin/env python3
# Copyright (c) 2021 by xfangfang. All Rights Reserved.
"""Pre-release resource integrity self-check for Macast.

Macast's packaged resources are declared in several places (``setup.py`` /
``MANIFEST.in``, ``setup_py2app.py`` and the GitHub Actions workflow).  When one
of them forgets an XML or a static asset the problem only surfaces on a user's
machine: a blank DLNA description, a broken settings page or a missing tray
icon.  This script consolidates the list of files that the application needs to
*start up* and to *describe itself over DLNA*, and fails loudly before a release
is cut.

What it checks
--------------
* the version file and the DLNA description / settings resources exist and are
  not empty;
* ``macast/xml/Description.xml`` is well-formed and every ``<serviceType>`` it
  advertises has a matching, parseable ``macast/xml/<Service>.xml`` -- this
  mirrors ``macast.protocol.DLNAProtocol.init_services`` so the check stays
  faithful to what actually happens at runtime;
* the web settings-page assets referenced by ``macast/xml/setting.html`` and the
  tray / application-bundle icons are present;
* every path declared in the ``XMLPath`` enum (``macast/utils.py``) is covered by
  this script, so the two cannot silently drift apart;
* ``MANIFEST.in`` actually ships the package resources, catching files that would
  be dropped from the pip / sdist build.

Usage
-----
    python scripts/check_resources.py            # check the repository it lives in
    python scripts/check_resources.py --root .   # check an explicit project root

Exit code is ``0`` when everything is in order and ``1`` when at least one
problem is found, so it can be used directly as a CI gate.
"""

import argparse
import fnmatch
import os
import re
import sys
import xml.etree.ElementTree as ET

# Project layout (relative to the project root).  Forward slashes are used
# everywhere so reports and pattern matching behave the same on every OS.
PACKAGE = "macast"
XML_DIR = "macast/xml"
ASSETS_DIR = "macast/assets"
FONTS_DIR = "macast/assets/fonts"

VERSION_FILE = "macast/.version"
DESCRIPTION_XML = "macast/xml/Description.xml"

# UPnP device description namespace used by Description.xml.
UPNP_DEVICE_NS = "urn:schemas-upnp-org:device-1-0"

# DLNA description resources that are *not* derived from Description.xml.
# These mirror XMLPath.PROTOCOL_INFO / XMLPath.SETTING_PAGE in macast/utils.py.
DLNA_EXTRA_FILES = [
    "macast/xml/SinkProtocolInfo.csv",
    "macast/xml/setting.html",
]

# Static assets served at /assets and referenced by macast/xml/setting.html.
WEB_UI_ASSETS = [
    "macast/assets/vue@2.6.14.js",
    "macast/assets/vue-resource@1.5.3.js",
    "macast/assets/element-ui@2.15.7.js",
    "macast/assets/element-ui@2.15.7.css",
    "macast/assets/icon.png",
    "macast/assets/avatar.png",
    "macast/assets/icon.ico",
    # element-ui icon font, pulled in by element-ui@2.15.7.css.
    "macast/assets/fonts/element-icons.woff",
    "macast/assets/fonts/element-icons.ttf",
]

# Tray / menu-bar icons (macast/macast.py ICON_MAP) plus the application-bundle
# icons used by setup_py2app.py (icns) and the pyinstaller builds (ico).
ICON_ASSETS = [
    "macast/assets/icon.png",
    "macast/assets/icon.ico",
    "macast/assets/icon.icns",
    "macast/assets/menu_light.png",
    "macast/assets/menu_dark.png",
    "macast/assets/menu_light_large.png",
    "macast/assets/menu_dark_large.png",
]


class Reporter:
    """Collects results and prints a grouped, plain-text report."""

    def __init__(self):
        self.failures = 0
        self.warnings = 0
        self.checks = 0

    def section(self, title):
        print("\n== {} ==".format(title))

    def ok(self, msg):
        self.checks += 1
        print("  [ OK ] {}".format(msg))

    def warn(self, msg):
        self.checks += 1
        self.warnings += 1
        print("  [WARN] {}".format(msg))

    def fail(self, msg):
        self.checks += 1
        self.failures += 1
        print("  [FAIL] {}".format(msg))


def check_present(root, rel, rep):
    """Report on a single file, returning True when it exists and is non-empty."""
    path = os.path.join(root, rel)
    if not os.path.isfile(path):
        rep.fail("missing: {}".format(rel))
        return False
    if os.path.getsize(path) == 0:
        rep.fail("empty: {}".format(rel))
        return False
    rep.ok(rel)
    return True


def check_present_group(root, title, rels, rep):
    """Check a group of files, de-duplicating so shared assets are reported once."""
    rep.section(title)
    verified = []
    for rel in sorted(set(rels)):
        if check_present(root, rel, rep):
            verified.append(rel)
    return verified


def check_dlna_description(root, rep):
    """Mirror DLNAProtocol.init_services: parse Description.xml, then for every
    advertised serviceType verify macast/xml/<Service>.xml exists and parses.

    Returns the list of macast/xml paths verified here (Description + services).
    """
    rep.section("DLNA description (mirrors protocol.init_services)")
    verified = []

    desc_path = os.path.join(root, DESCRIPTION_XML)
    if not os.path.isfile(desc_path):
        rep.fail("missing: {} (cannot derive service files)".format(DESCRIPTION_XML))
        return verified
    if os.path.getsize(desc_path) == 0:
        rep.fail("empty: {}".format(DESCRIPTION_XML))
        return verified

    try:
        tree = ET.parse(desc_path)
    except ET.ParseError as exc:
        rep.fail("{} is not well-formed XML: {}".format(DESCRIPTION_XML, exc))
        return verified
    rep.ok("{} parses".format(DESCRIPTION_XML))
    verified.append(DESCRIPTION_XML)

    services = []
    tag = "{{{}}}serviceType".format(UPNP_DEVICE_NS)
    for element in tree.getroot().iter(tag):
        text = (element.text or "").strip()
        # e.g. "urn:schemas-upnp-org:service:AVTransport:1" -> "AVTransport"
        parts = text.split(":")
        if len(parts) < 4 or not parts[3]:
            rep.fail("malformed <serviceType> in Description.xml: {!r}".format(text))
            continue
        services.append(parts[3])

    if not services:
        rep.warn("no <serviceType> entries advertised in Description.xml")

    for service in services:
        rel = "{}/{}.xml".format(XML_DIR, service)
        path = os.path.join(root, rel)
        if not os.path.isfile(path):
            rep.fail("service '{}' advertised but missing: {}".format(service, rel))
            continue
        try:
            ET.parse(path)
        except ET.ParseError as exc:
            rep.fail("{} is not well-formed XML: {}".format(rel, exc))
            continue
        rep.ok("{} parses".format(rel))
        verified.append(rel)

    return verified


def check_version(root, rep):
    rep.section("Version")
    path = os.path.join(root, VERSION_FILE)
    if not os.path.isfile(path):
        rep.fail("missing: {}".format(VERSION_FILE))
        return
    with open(path, encoding="utf-8") as handle:
        version = handle.read().strip()
    if not version:
        rep.fail("empty: {}".format(VERSION_FILE))
        return
    if not re.match(r"^\d+(\.\d+)*", version):
        rep.warn("{} does not look like a version: {!r}".format(VERSION_FILE, version))
    else:
        rep.ok("{} = {}".format(VERSION_FILE, version))


def check_i18n(root, rep):
    """The translation sources (*.po) are compiled to *.mo at build time, so the
    check requires the sources, not the build artifacts."""
    rep.section("i18n translation sources")
    i18n_root = os.path.join(root, "i18n")
    if not os.path.isdir(i18n_root):
        rep.fail("missing directory: i18n/")
        return
    found = 0
    for name in sorted(os.listdir(i18n_root)):
        messages_dir = os.path.join(i18n_root, name, "LC_MESSAGES")
        if not os.path.isdir(messages_dir):
            continue
        rel = "i18n/{}/LC_MESSAGES/macast.po".format(name)
        if check_present(root, rel, rep):
            found += 1
    if found == 0:
        rep.fail("no i18n/*/LC_MESSAGES/macast.po sources found")


def check_xmlpath_drift(root, covered, rep):
    """Guard against macast/utils.py:XMLPath drifting away from this script.

    Every ``BASE_PATH + '/xml/...'`` entry in the XMLPath enum must be among the
    files this script already verified, so adding a new XMLPath entry without
    teaching the check about it is caught here.
    """
    rep.section("XMLPath drift guard (macast/utils.py)")
    utils_path = os.path.join(root, PACKAGE, "utils.py")
    try:
        with open(utils_path, encoding="utf-8") as handle:
            source = handle.read()
    except OSError as exc:
        rep.warn("cannot read {}: {}".format(os.path.join(PACKAGE, "utils.py"), exc))
        return

    refs = re.findall(r"BASE_PATH\s*\+\s*['\"](/xml/[^'\"]+)['\"]", source)
    if not refs:
        rep.warn("no XMLPath entries parsed -- the enum may have changed shape")
        return

    covered_set = set(covered)
    for ref in refs:
        rel = "{}/{}".format(PACKAGE, ref.lstrip("/")).replace("//", "/")
        if rel in covered_set:
            rep.ok("XMLPath -> {} is verified".format(rel))
        else:
            rep.fail(
                "XMLPath references {} but the self-check does not verify it "
                "(add it to check_resources.py)".format(rel)
            )


def load_manifest(root):
    """Parse MANIFEST.in into a list of (directive, [args]) tuples."""
    path = os.path.join(root, "MANIFEST.in")
    if not os.path.isfile(path):
        return None
    directives = []
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            tokens = stripped.split()
            directives.append((tokens[0], tokens[1:]))
    return directives


def manifest_covers(directives, rel):
    """Return True when MANIFEST.in's include directives ship ``rel``.

    Only the directives Macast actually uses are interpreted: ``include`` (glob
    matched against the path) and ``recursive-include <dir> <pattern>...``
    (pattern matched against the file name for any file under <dir>).
    """
    rel = rel.replace(os.sep, "/")
    name = os.path.basename(rel)
    for directive, args in directives:
        if directive == "include":
            for pattern in args:
                if fnmatch.fnmatch(rel, pattern):
                    return True
        elif directive == "recursive-include" and args:
            base = args[0].rstrip("/")
            if rel == base or rel.startswith(base + "/"):
                for pattern in args[1:]:
                    if fnmatch.fnmatch(name, pattern):
                        return True
    return False


def check_manifest(root, package_files, rep):
    """Verify MANIFEST.in ships every packaged resource and has no dead patterns.

    ``setup.py`` uses ``include_package_data=True``, so MANIFEST.in is the source
    of truth for what lands inside the pip / sdist build.  A resource missing
    here is silently dropped from that build.
    """
    rep.section("MANIFEST.in coverage")
    directives = load_manifest(root)
    if directives is None:
        rep.fail("missing: MANIFEST.in")
        return

    for rel in sorted(set(package_files)):
        if manifest_covers(directives, rel):
            rep.ok("shipped by MANIFEST.in: {}".format(rel))
        else:
            rep.fail("not shipped by MANIFEST.in: {}".format(rel))

    # Flag recursive-include directives that match nothing, e.g. a pattern left
    # behind after the files (or directory) were removed.
    for directive, args in directives:
        if directive != "recursive-include" or not args:
            continue
        base = args[0].rstrip("/")
        base_dir = os.path.join(root, base)
        if not os.path.isdir(base_dir):
            rep.warn(
                "MANIFEST.in references '{}' which does not exist".format(base)
            )
            continue
        patterns = args[1:]
        matched = False
        for current, _dirs, files in os.walk(base_dir):
            for filename in files:
                if any(fnmatch.fnmatch(filename, pat) for pat in patterns):
                    matched = True
                    break
            if matched:
                break
        if not matched:
            rep.warn(
                "MANIFEST.in pattern '{} {}' matches no files".format(
                    base, " ".join(patterns)
                )
            )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    default_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    parser.add_argument(
        "--root",
        default=default_root,
        help="project root to check (default: the repository containing this script)",
    )
    args = parser.parse_args(argv)
    root = os.path.abspath(args.root)

    print("Macast resource integrity self-check")
    print("root: {}".format(root))

    rep = Reporter()

    check_version(root, rep)

    xml_verified = check_dlna_description(root, rep)
    dlna_extra = check_present_group(root, "DLNA description (other resources)",
                                     DLNA_EXTRA_FILES, rep)
    web_assets = check_present_group(root, "Web settings-page assets",
                                     WEB_UI_ASSETS, rep)
    icon_assets = check_present_group(root, "Tray / application icons",
                                      ICON_ASSETS, rep)
    check_i18n(root, rep)

    # The xml/ paths covered (Description + service XMLs + csv + setting.html)
    # are exactly what the XMLPath enum should reference.
    check_xmlpath_drift(root, xml_verified + dlna_extra, rep)

    # Resources that ship *inside* the macast package and therefore depend on
    # MANIFEST.in.  (i18n is intentionally excluded: it is bundled separately by
    # py2app / pyinstaller and the app falls back to English when absent.)
    package_files = [VERSION_FILE] + xml_verified + dlna_extra + web_assets + icon_assets
    check_manifest(root, package_files, rep)

    rep.section("Summary")
    print("  checks run:    {}".format(rep.checks))
    print("  warnings:      {}".format(rep.warnings))
    print("  checks failed: {}".format(rep.failures))
    if rep.failures:
        print("\nFAILED: release-critical resources are missing or unshipped.")
        return 1
    print("\nOK: all release-critical resources are present.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
