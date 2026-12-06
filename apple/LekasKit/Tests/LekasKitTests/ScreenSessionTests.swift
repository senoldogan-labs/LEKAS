import Foundation
import Testing

@testable import LekasKit

private func picture(_ title: String = "a") -> ScreenFrame {
    ScreenFrame(url: "https://example.com", title: title, width: 1280, height: 720, jpeg: Data([1, 2, 3]))
}

/// A session that has shown a picture, so "Devral" is offered.
private func watching() -> ScreenSession {
    var session = ScreenSession()
    _ = session.handle(.frame(picture()))
    return session
}

/// A session whose owner holds the browser.
private func holding() -> ScreenSession {
    var session = watching()
    _ = session.handle(.tapTakeover)
    _ = session.handle(.takeoverAnswered(TakeoverResult(held: true, url: nil)))
    return session
}

private func feed(_ session: inout ScreenSession, _ inputs: ScreenSessionInput...) {
    for input in inputs { _ = session.handle(input) }
}

@Test func aSessionStartsWatchingSmallWithNothingToOffer() {
    let session = ScreenSession()
    #expect((session.presentation, session.control) == (.mini, .agent))
    #expect(session.frame == nil && session.action == nil && session.statusLine == nil)
    #expect(!session.acceptsInput)
}

@Test func framesReplaceEachOtherAndIdleKeepsTheLastOne() {
    var session = ScreenSession()
    feed(&session, .frame(picture("1")), .idle)
    #expect(session.isIdle && session.frame?.title == "1")
    feed(&session, .frame(picture("2")))
    #expect(!session.isIdle && session.frame?.title == "2")
}

@Test func theOwnerExpandsAndCollapsesThePicture() {
    var session = watching()
    feed(&session, .expand)
    #expect(session.presentation == .expanded)
    feed(&session, .collapse)
    #expect(session.presentation == .mini)
}

// MARK: Taking over and handing back

@Test func takingOverNeedsAPictureToTakeOver() {
    var empty = ScreenSession()
    #expect(empty.handle(.tapTakeover) == [] && empty.control == .agent)
    var session = watching()
    #expect(session.action == .takeover && session.action?.title == "Devral")
    #expect(session.handle(.tapTakeover) == [.requestTakeover])
    #expect(session.control == .takingOver && session.action == nil && session.statusLine == "Devralınıyor…")
    #expect(session.handle(.tapTakeover) == [], "a second tap while waiting does nothing")
}

@Test func anAnsweredTakeoverExpandsAndGivesTheOwnerTheControls() {
    let session = holding()
    #expect((session.control, session.presentation) == (.owner, .expanded))
    #expect(session.statusLine == "Sen kullanıyorsun" && session.acceptsInput)
    #expect(session.action == .handback && session.action?.title == "Geri ver")
}

@Test func aTakeoverTheDaemonDeclinesLeavesTheAgentInControl() {
    var session = watching()
    feed(&session, .tapTakeover, .takeoverAnswered(TakeoverResult(held: false, url: nil)))
    #expect(session.control == .agent && session.notice == .notTakenOver)
}

@Test func handingBackWaitsForTheAnswerThenOffersTakeoverAgain() {
    var session = holding()
    #expect(session.handle(.tapHandback) == [.requestHandback])
    #expect(session.control == .handingBack && session.statusLine == "Geri veriliyor…" && !session.acceptsInput)
    #expect(session.handle(.tapHandback) == [])
    feed(&session, .handbackAnswered(HandbackResult(held: false)))
    #expect(session.control == .handedBack && session.statusLine == "Geri verildi")
    #expect(session.handle(.tapTakeover) == [.requestTakeover])
}

@Test func handBackIsOnlyOfferedToTheOwner() {
    var session = watching()
    #expect(session.handle(.tapHandback) == [] && session.control == .agent)
}

// MARK: The stream and the answers disagree

@Test func theStreamSayingHeldAndReleasedMovesControlWithoutARequest() {
    var session = watching()
    #expect(session.handle(.held) == [] && session.control == .owner)
    feed(&session, .released)
    #expect(session.control == .handedBack)
    feed(&session, .released)
    #expect(session.control == .handedBack)
}

@Test func anAnswerThatArrivesAfterTheStreamAlreadySaidItChangesNothing() {
    var taking = watching()
    feed(&taking, .tapTakeover, .held, .takeoverAnswered(TakeoverResult(held: true, url: nil)))
    #expect(taking.control == .owner && taking.presentation == .expanded)
    var giving = holding()
    feed(&giving, .tapHandback, .released, .handbackAnswered(HandbackResult(held: false)))
    #expect(giving.control == .handedBack)
}

@Test func aStaleEventWhileARequestIsInFlightIsIgnored() {
    var taking = watching()
    feed(&taking, .tapTakeover, .released)
    #expect(taking.control == .takingOver, "a release from before the takeover")
    var giving = holding()
    feed(&giving, .tapHandback, .held)
    #expect(giving.control == .handingBack, "a hold from before the hand-back")
}

// MARK: Failed requests

@Test func aConflictMeansTheBrowserIsNotTheOwnersAnyMore() {
    for kind in [ScreenRequestKind.input, .handback] {
        var session = holding()
        if kind == .handback { feed(&session, .tapHandback) }
        feed(&session, .requestFailed(kind, status: 409))
        #expect(session.control == .agent && session.notice == .notYoursAnymore, "\(kind)")
        #expect(session.statusLine == "Çalışma artık senin elinde değil")
    }
    var taking = watching()
    feed(&taking, .tapTakeover, .requestFailed(.takeover, status: 409))
    #expect(taking.control == .agent && taking.notice == .notYoursAnymore)
}

@Test func otherFailuresPutControlBackAndSayWhy() {
    var taking = watching()
    feed(&taking, .tapTakeover, .requestFailed(.takeover, status: 500))
    #expect(taking.control == .agent && taking.statusLine == "İstek başarısız (HTTP 500)")
    var giving = holding()
    feed(&giving, .tapHandback, .requestFailed(.handback, status: nil))
    #expect(giving.control == .owner && giving.statusLine == "Yanıt alınamadı")
    var typing = holding()
    feed(&typing, .requestFailed(.input, status: 422))
    #expect(typing.control == .owner && typing.notice == .requestFailed(status: 422))
}

@Test func aLateFailureOfARequestTheStreamSettledSaysNothing() {
    var session = watching()
    feed(&session, .tapTakeover, .held, .requestFailed(.takeover, status: nil))
    #expect(session.control == .owner && session.notice == nil)
}

@Test func aNoticeGoesWhenDismissedOrWhenTheOwnerActsAgain() {
    var session = watching()
    feed(&session, .tapTakeover, .requestFailed(.takeover, status: 500), .dismissNotice)
    #expect(session.notice == nil)
    feed(&session, .tapTakeover, .requestFailed(.takeover, status: 500), .tapTakeover)
    #expect(session.notice == nil && session.control == .takingOver)
}
