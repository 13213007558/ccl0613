"""Unit tests for path normalisation helpers used by the storage file API."""

from __future__ import annotations

import pytest

from storage3._async.file_api import relative_path_to_parts as async_relative_path_to_parts
from storage3._sync.file_api import relative_path_to_parts as sync_relative_path_to_parts


@pytest.mark.parametrize(
    "fn",
    [sync_relative_path_to_parts, async_relative_path_to_parts],
    ids=["sync", "async"],
)
class TestRelativePathToParts:
    """Verify both the sync and async copies of relative_path_to_parts behave identically."""

    def test_simple_filename(self, fn) -> None:
        assert fn("foobar.txt") == ("foobar.txt",)

    def test_nested_path(self, fn) -> None:
        assert fn("example/nested.jpg") == ("example", "nested.jpg")

    def test_deeply_nested(self, fn) -> None:
        assert fn("a/b/c/d/file.txt") == ("a", "b", "c", "d", "file.txt")

    def test_leading_slash(self, fn) -> None:
        assert fn("/leading/slash.png") == ("leading", "slash.png")

    def test_multiple_leading_slashes(self, fn) -> None:
        assert fn("///leading/slash.png") == ("leading", "slash.png")

    def test_trailing_slash(self, fn) -> None:
        assert fn("folder/file.txt/") == ("folder", "file.txt")

    def test_leading_and_trailing_slashes(self, fn) -> None:
        assert fn("/folder/file.txt/") == ("folder", "file.txt")

    def test_spaces_in_filename(self, fn) -> None:
        assert fn("my file.txt") == ("my file.txt",)

    def test_spaces_in_folder_and_filename(self, fn) -> None:
        assert fn("my folder/my file.txt") == ("my folder", "my file.txt")

    def test_non_ascii_filename(self, fn) -> None:
        assert fn("日本語ファイル.txt") == ("日本語ファイル.txt",)

    def test_non_ascii_path(self, fn) -> None:
        assert fn("文件夹/文件.txt") == ("文件夹", "文件.txt")

    def test_mixed_non_ascii_and_ascii(self, fn) -> None:
        assert fn("folder/日本語/file.txt") == ("folder", "日本語", "file.txt")

    def test_double_slashes_in_middle(self, fn) -> None:
        assert fn("folder//file.txt") == ("folder", "file.txt")

    def test_multiple_slashes_in_middle(self, fn) -> None:
        assert fn("folder///file.txt") == ("folder", "file.txt")

    def test_hash_in_filename(self, fn) -> None:
        """Hash (#) is a URL fragment delimiter but should be treated as a literal character in filenames."""
        assert fn("file#1.txt") == ("file#1.txt",)

    def test_question_mark_in_filename(self, fn) -> None:
        """Question mark (?) is a URL query separator but should be treated as a literal character in filenames."""
        assert fn("file?.txt") == ("file?.txt",)

    def test_at_sign_in_filename(self, fn) -> None:
        assert fn("file@2x.txt") == ("file@2x.txt",)

    def test_ampersand_in_filename(self, fn) -> None:
        assert fn("a&b.txt") == ("a&b.txt",)

    def test_empty_string(self, fn) -> None:
        assert fn("") == ()

    def test_only_slashes(self, fn) -> None:
        assert fn("///") == ()

    def test_percent_in_filename(self, fn) -> None:
        """Literal percent signs in filenames should not be interpreted as percent-encoding."""
        assert fn("100%file.txt") == ("100%file.txt",)

    def test_plus_in_filename(self, fn) -> None:
        assert fn("file+copy.txt") == ("file+copy.txt",)

    def test_unicode_emoji_in_filename(self, fn) -> None:
        assert fn("🎉party/file📸.jpg") == ("🎉party", "file📸.jpg")

    def test_windows_style_backslash_preserved(self, fn) -> None:
        """Backslashes are not path separators in object storage; they should be preserved as-is."""
        assert fn("folder\\file.txt") == ("folder\\file.txt",)
