"""Typed doors to the PyObjC frameworks computer use calls. PyObjC has no type stubs and is not installed on Linux, so
each framework is imported by name on first use and seen through a Protocol that lists only what LEKAS calls."""

import importlib
from collections.abc import Mapping, Sequence
from functools import cache
from typing import Protocol, cast


class CFObject(Protocol):
    """An opaque Core Foundation object (an image, an image source, an accessibility element...)."""


class CGPoint(Protocol):
    x: float
    y: float


class CGSize(Protocol):
    width: float
    height: float


class NSURL(Protocol):
    def lastPathComponent(self) -> str: ...


class NSURLClass(Protocol):
    def fileURLWithPath_(self, path: str) -> CFObject: ...


class NSMutableData(Protocol):
    def bytes(self) -> bytes: ...

    def length(self) -> int: ...


class NSMutableDataClass(Protocol):
    def data(self) -> NSMutableData: ...


class RunningApp(Protocol):
    def bundleIdentifier(self) -> str | None: ...

    def bundleURL(self) -> NSURL | None: ...


class RunningAppClass(Protocol):
    def runningApplicationWithProcessIdentifier_(self, pid: int) -> RunningApp | None: ...


class AppKit(Protocol):
    NSURL: NSURLClass
    NSMutableData: NSMutableDataClass
    NSRunningApplication: RunningAppClass


class Quartz(Protocol):
    def CGWindowListCopyWindowInfo(self, option: int, relative_to: int) -> Sequence[Mapping[str, object]]: ...

    def CGImageSourceCreateWithURL(self, url: CFObject, options: None) -> CFObject | None: ...

    def CGImageSourceCreateThumbnailAtIndex(
        self, source: CFObject, index: int, options: Mapping[str, object]
    ) -> CFObject | None: ...

    def CGImageGetWidth(self, image: CFObject) -> int: ...

    def CGImageGetHeight(self, image: CFObject) -> int: ...

    def CGImageDestinationCreateWithData(
        self, data: NSMutableData, kind: str, count: int, options: None
    ) -> CFObject | None: ...

    def CGImageDestinationAddImage(
        self, destination: CFObject, image: CFObject, options: Mapping[str, float]
    ) -> None: ...

    def CGImageDestinationFinalize(self, destination: CFObject) -> bool: ...

    def CGPointMake(self, x: float, y: float) -> CGPoint: ...

    def CGEventCreate(self, source: None) -> CFObject: ...

    def CGEventGetLocation(self, event: CFObject) -> CGPoint: ...

    def CGEventCreateKeyboardEvent(self, source: None, key_code: int, down: bool) -> CFObject: ...  # noqa: FBT001 - C API

    def CGEventKeyboardSetUnicodeString(self, event: CFObject, length: int, text: str) -> None: ...

    def CGEventSetFlags(self, event: CFObject, flags: int) -> None: ...

    def CGEventPostToPid(self, pid: int, event: CFObject) -> None: ...

    def CGEventCreateMouseEvent(self, source: None, kind: int, at: CGPoint, button: int) -> CFObject: ...

    def CGEventPost(self, tap: int, event: CFObject) -> None: ...

    def CGWarpMouseCursorPosition(self, at: CGPoint) -> int: ...


class ApplicationServices(Protocol):
    def AXIsProcessTrusted(self) -> bool: ...

    def AXUIElementCreateApplication(self, pid: int) -> CFObject: ...

    def AXUIElementCopyAttributeValue(
        self, element: CFObject, attribute: str, out: None
    ) -> tuple[int, CFObject | Sequence[CFObject] | None]: ...

    def AXUIElementPerformAction(self, element: CFObject, action: str) -> int: ...

    def AXUIElementSetAttributeValue(self, element: CFObject, attribute: str, value: str | bool) -> int: ...  # noqa: FBT001 - C API

    def AXValueGetValue(self, value: CFObject, kind: int, out: None) -> tuple[bool, object]: ...

    def AXUIElementCopyMultipleAttributeValues(
        self, element: CFObject, attributes: Sequence[str], options: int, out: None
    ) -> tuple[int, Sequence[object] | None]: ...


@cache
def appkit() -> AppKit:
    """AppKit, imported on first use."""
    return cast(AppKit, importlib.import_module("AppKit"))


@cache
def quartz() -> Quartz:
    """Quartz (Core Graphics and ImageIO), imported on first use."""
    return cast(Quartz, importlib.import_module("Quartz"))


@cache
def application_services() -> ApplicationServices:
    """ApplicationServices (the Accessibility API), imported on first use."""
    return cast(ApplicationServices, importlib.import_module("ApplicationServices"))
