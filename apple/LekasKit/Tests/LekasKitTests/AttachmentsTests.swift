import Foundation
import Testing

@testable import LekasKit

@Test func aDaemonWithoutTheFlagTakesNoAttachments() throws {
    let health = try daemonHealth(from: Data(#"{"status":"ok","version":"0.1.0"}"#.utf8))
    #expect(health == DaemonHealth(version: "0.1.0", acceptsAttachments: false))
}

@Test func aDaemonThatSaysSoTakesAttachments() throws {
    let health = try daemonHealth(from: Data(#"{"status":"ok","version":"0.2.0","attachments":true}"#.utf8))
    #expect(health.acceptsAttachments)
}

@Test func anUploadIsTheRawBytesWithTypeAndEncodedName() throws {
    let request = try AttachmentRequests.upload(name: "Çay fişi 1/2.jpg", mime: "image/jpeg", data: Data([1, 2, 3]))
    #expect((request.method, request.path, request.body) == (.post, "/attachments", Data([1, 2, 3])))
    #expect(request.headers == ["Content-Type": "image/jpeg", "X-Lekas-Filename": "%C3%87ay%20fi%C5%9Fi%201%2F2.jpg"])
}

@Test func theDaemonWouldRefuseANamelessOrTooBigFile() throws {
    #expect(throws: AttachmentRequestError.self) {
        try AttachmentRequests.upload(name: "", mime: "text/plain", data: Data())
    }
    let tooBig = Data(count: AttachmentRequests.maxBytes + 1)
    #expect(throws: AttachmentRequestError.self) {
        try AttachmentRequests.upload(name: "a.mov", mime: "video/quicktime", data: tooBig)
    }
}

@Test func theUploadAnswerNamesTheFile() throws {
    let body = Data(#"{"id":"att_0a1b","name":"a.jpg","mime":"image/jpeg","size":3}"#.utf8)
    #expect(
        try AttachmentRequests.uploaded(from: body)
            == UploadedAttachment(id: "att_0a1b", name: "a.jpg", mime: "image/jpeg", size: 3))
}

@Test func aRunSendsOnlyTheIdsOfItsAttachments() throws {
    #expect(String(decoding: try startRunBody(prompt: "Merhaba", attachmentIds: []), as: UTF8.self) == #"{"prompt":"Merhaba"}"#)
    let body = try startRunBody(prompt: "Bu ne?", attachmentIds: ["att_1", "att_2"])
    #expect(String(decoding: body, as: UTF8.self) == #"{"attachments":["att_1","att_2"],"prompt":"Bu ne?"}"#)
}
