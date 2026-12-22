"""backend.whiteboard.native_scan: Objective-C and Swift definitions with line ranges, calls and entries, and the
function level GET code/functions builds from them."""
from __future__ import annotations

import pytest

from backend.whiteboard.functions import file_functions
from backend.whiteboard.native_scan import blank, language_of, scan

OBJC = '''#import "RNFoo.h"
#import <React/RCTLog.h>

@interface RNFoo ()
@property (nonatomic, assign) BOOL busy;
- (void)hidden;
@end

static BOOL RNFooEqual(CGFloat a, CGFloat b)
{
  return a == b; // a { in a comment
}

@implementation RNFoo {
  NSString *_name;
}

RCT_EXPORT_MODULE()

/// Shows the panel.
- (void)show
{
  [self moveTo:1 animated:YES];
  NSLog(@"} not a brace");
}

- (void)moveTo:(int)x
      animated:(BOOL)animated
{
  if (RNFooEqual(x, 0)) {
    [self reset];
  }
}

- (void)moveTo:(int)x
{
  [self moveTo:x animated:NO];
}

+ (instancetype)reset
{
  return [[self alloc] init];
}

RCT_EXPORT_METHOD(open:(NSString *)name resolver:(RCTPromiseResolveBlock)resolve)
{
  [self show];
}

RCT_REMAP_METHOD(close, closeWithReason:(NSString *)reason)
{
}

@end
'''

HEADER = '''#import <UIKit/UIKit.h>

@protocol RNFooDelegate <NSObject>
- (void)fooDidOpen:(RNFoo *)foo;
@end

@interface RNFoo : UIView
- (void)moveTo:(int)x animated:(BOOL)animated NS_SWIFT_NAME(move(to:animated:));
@end

RCT_EXTERN BOOL
RNFooEqual(CGFloat a, CGFloat b);
'''

SWIFT = '''import Foundation

/// Keeps the badge count.
public final class BadgeStore: NSObject {
  private var pending: [String: Int] = [:]
  var onChange: ((Int) -> Void)? = nil {
    didSet { notify() }
  }

  public var count: Int {
    pending.count
  }

  override init() {
    super.init()
  }

  @discardableResult
  public func add(_ key: String) -> Bool {
    pending[key] = 1
    notify()
    return true
  }

  public func remove(
    key: String,
    silently: Bool = false
  ) throws -> Int? where Self: NSObject {
    let s = "notify() { in a string"
    return pending.removeValue(forKey: key)
  }

  private func notify() {
    print(count)
  }

  enum Change {
    case added(String)

    var key: String {
      switch self { case .added(let k): return k }
    }
  }
}

protocol BadgeObserver: AnyObject {
  func badgeDidChange(to count: Int)
  var wantsUpdates: Bool { get }
}

extension BadgeStore {
  class func make() -> BadgeStore { BadgeStore() }
}

func formatBadge(_ count: Int) -> String {
  return count > 99 ? "99+" : "\\(count)"
}
'''


# Input: cards (list[dict]), name (str)
# Output: dict
# Processing: The first card (or member of a card) with this name.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def card(cards, name):
    for c in cards:
        if c["name"] == name:
            return c
        for m in c.get("members", []):
            if m["name"] == name:
                return m
    raise AssertionError(f"no card {name}: {[c['name'] for c in cards]}")


# Input: none
# Output: None
# Processing: Which files the scanner takes: .m/.mm/.swift, an ObjC .h only (a C++ header stays with the outline).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_language_of():
    assert language_of("a/B.m", "") == "objc" and language_of("a/B.mm", "") == "objc"
    assert language_of("a/B.swift", "") == "swift"
    assert language_of("a/B.h", HEADER) == "objc"
    assert language_of("a/vec.h", "#pragma once\nstruct V { int x; };\n") is None
    assert language_of("a/b.py", "") is None


# Input: none
# Output: None
# Processing: Blanking keeps offsets and newlines and wipes comments, strings and preprocessor lines only.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_blank_keeps_offsets():
    for text, swift in ((OBJC, False), (SWIFT, True)):
        out = blank(text, swift)
        assert len(out) == len(text) and out.count("\n") == text.count("\n")
    assert "not a brace" not in blank(OBJC, False) and "import" not in blank(OBJC, False)
    assert "in a string" not in blank(SWIFT, True) and "pending.count" in blank(SWIFT, True)


# Input: none
# Output: None
# Processing: Objective-C: the class extension is dropped (Foo is implemented here), methods by whole selector (multi-line too) with exact ranges, macro methods are entries, C functions are top-level cards, calls by send.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_objc_methods_ranges_and_calls():
    found = scan("ios/RNFoo.m", OBJC)
    cards = found["items"]
    assert [c["name"] for c in cards] == ["RNFooEqual", "RNFoo"]
    assert card(cards, "RNFooEqual")["lines"] == [9, 12]
    foo = card(cards, "RNFoo")
    assert foo["kind"] == "class" and foo["lines"] == [14, 54]
    assert [m["name"] for m in foo["members"]] == ["show", "moveTo:animated:", "moveTo:", "reset",
                                                    "open:resolver:", "closeWithReason:"]
    assert card(cards, "show")["lines"] == [21, 25] and card(cards, "show")["doc"] == "Shows the panel."
    assert card(cards, "moveTo:animated:")["lines"] == [27, 33]
    assert card(cards, "moveTo:")["lines"] == [35, 38]
    assert card(cards, "reset")["sig"] == "+ (instancetype)reset"
    assert card(cards, "open:resolver:")["lines"] == [45, 48]
    assert found["reasons"] == {"RNFoo.open:resolver:": "exported to JavaScript as open",
                                "RNFoo.closeWithReason:": "exported to JavaScript as close"}
    calls = {(c["from"], c["to"]) for c in found["calls"]}
    assert calls == {("RNFoo.show", "RNFoo.moveTo:animated:"), ("RNFoo.moveTo:animated:", "RNFooEqual"),
                     ("RNFoo.moveTo:animated:", "RNFoo.reset"), ("RNFoo.moveTo:", "RNFoo.moveTo:animated:"),
                     ("RNFoo.open:resolver:", "RNFoo.show")}


# Input: none
# Output: None
# Processing: An ObjC header: protocol and interface with bodyless method declarations, a C prototype across two lines.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_objc_header_declarations():
    cards = scan("ios/RNFoo.h", HEADER)["items"]
    assert [c["name"] for c in cards] == ["RNFooDelegate", "RNFoo", "RNFooEqual"]
    assert card(cards, "fooDidOpen:")["lines"] == [4, 4]
    assert card(cards, "moveTo:animated:")["lines"] == [8, 8]
    assert card(cards, "RNFooEqual")["lines"] == [11, 12]


# Input: none
# Output: None
# Processing: Swift: types hold func, init, subscript and computed properties (stored ones and observers skipped), a nested type is its own card, attribute lines start a range, multi-line signatures end at their body, protocol requirements are one line, calls by name.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_swift_definitions_ranges_and_calls():
    found = scan("ios/BadgeStore.swift", SWIFT)
    cards = found["items"]
    assert [(c["name"], c["kind"]) for c in cards] == [
        ("BadgeStore", "class"), ("Change", "class"), ("BadgeObserver", "class"), ("BadgeStore", "class"),
        ("formatBadge", "function")]
    store = cards[0]
    assert store["lines"] == [4, 44] and store["doc"] == "Keeps the badge count."
    assert [m["name"] for m in store["members"]] == ["count", "init", "add", "remove", "notify"]
    assert card(cards, "count")["lines"] == [10, 12]
    assert card(cards, "init")["lines"] == [14, 16]
    assert card(cards, "add")["lines"] == [18, 23] and card(cards, "add")["sig"] == "public func add(_ key: String) -> Bool"
    assert card(cards, "remove")["lines"] == [25, 31]
    assert card(cards, "notify")["lines"] == [33, 35]
    assert cards[1]["lines"] == [37, 43] and cards[2]["lines"] == [46, 49] and cards[3]["lines"] == [51, 53]
    assert card(cards, "key")["lines"] == [40, 42]
    assert card(cards, "badgeDidChange")["lines"] == [47, 47] and card(cards, "wantsUpdates")["lines"] == [48, 48]
    assert card(cards, "make")["lines"] == [52, 52]
    assert card(cards, "formatBadge")["lines"] == [55, 57]
    calls = {(c["from"], c["to"]) for c in found["calls"]}
    assert ("BadgeStore.add", "BadgeStore.notify") in calls
    assert ("BadgeStore.remove", "BadgeStore.notify") not in calls  # only in a string


# Input: tmp_path (Path)
# Output: None
# Processing: file_functions gives .m and .swift files a function level (language, cards, calls, entries, text); a C++ header still uses the outline.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_file_functions_uses_the_scanner(tmp_path):
    (tmp_path / "ios").mkdir()
    (tmp_path / "ios/RNFoo.m").write_text(OBJC)
    (tmp_path / "ios/BadgeStore.swift").write_text(SWIFT)
    (tmp_path / "ios/vec.h").write_text("#pragma once\nstruct Vec { int x; };\nint dot(Vec a, Vec b);\n")
    objc = file_functions(tmp_path, "ios/RNFoo.m")
    assert objc["language"] == "objc" and objc["text"] == OBJC and objc["lines"] == OBJC.count("\n") + 1
    assert card(objc["items"], "open:resolver:")["entry"] == "exported to JavaScript as open"
    assert card(objc["items"], "RNFoo")["entry"] == "its methods are used by other files"
    assert objc["calls"]
    swift = file_functions(tmp_path, "ios/BadgeStore.swift")
    assert swift["language"] == "swift" and card(swift["items"], "remove")["lines"] == [25, 31]
    assert file_functions(tmp_path, "ios/vec.h")["language"] == "cpp"
