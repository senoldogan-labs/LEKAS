import AVFoundation
import Speech
import os

/// Why dictation could not start or stopped early.
enum DictationProblem: Equatable {
    case microphoneDenied
    case speechDenied
    case unavailable
    case failed(String)
}

/// Turkish dictation into the composer: the microphone through `AVAudioEngine` into `SFSpeechRecognizer` (tr-TR), on
/// the device whenever the recognizer can. The owner is asked for the microphone and speech permissions on the first
/// tap only; the system remembers the answer. `onText` receives the whole transcript so far, live.
@MainActor
@Observable
final class Dictation {
    private(set) var isRecording = false
    private(set) var problem: DictationProblem?
    @ObservationIgnored private var engine: AVAudioEngine?
    @ObservationIgnored private var request: SFSpeechAudioBufferRecognitionRequest?
    @ObservationIgnored private var task: SFSpeechRecognitionTask?
    private static let log = Logger(subsystem: "com.senoldogan.lekas", category: "dictation")

    func start(onText: @escaping @MainActor @Sendable (String) -> Void) async {
        problem = nil
        guard await Self.microphoneAllowed() else { return problem = .microphoneDenied }
        guard await Self.speechAllowed() else { return problem = .speechDenied }
        guard let recognizer = SFSpeechRecognizer(locale: Locale(identifier: "tr-TR")), recognizer.isAvailable else {
            return problem = .unavailable
        }
        let request = SFSpeechAudioBufferRecognitionRequest()
        request.shouldReportPartialResults = true
        request.requiresOnDeviceRecognition = recognizer.supportsOnDeviceRecognition
        request.addsPunctuation = true
        do {
            engine = try Self.startedEngine(feeding: request)
        } catch {
            Self.log.error("dictation did not start: \(String(describing: error), privacy: .public)")
            problem = .failed(String(describing: error))
            return
        }
        self.request = request
        isRecording = true
        task = recognizer.recognitionTask(with: request) { [weak self] result, error in
            let text = result?.bestTranscription.formattedString
            let isFinal = result?.isFinal ?? false
            let failure = error.map { String(describing: $0) }
            Task { @MainActor in self?.received(text: text, isFinal: isFinal, failure: failure, onText: onText) }
        }
    }

    /// Stops listening; the recognizer still delivers its final transcript.
    func stop() {
        request?.endAudio()
        stopAudio()
        isRecording = false
    }

    func dismissProblem() {
        problem = nil
    }

    private func received(text: String?, isFinal: Bool, failure: String?, onText: @MainActor (String) -> Void) {
        if let text { onText(text) }
        if let failure {
            // After the owner stops, the recognizer reports "no speech" or a cancellation: not a problem then.
            if isRecording {
                Self.log.error("dictation failed: \(failure, privacy: .public)")
                problem = .failed(failure)
            } else {
                Self.log.debug("dictation ended: \(failure, privacy: .public)")
            }
        }
        if isFinal || failure != nil {
            stopAudio()
            (isRecording, task, request) = (false, nil, nil)
        }
    }

    private func stopAudio() {
        guard let engine else { return }
        engine.stop()
        engine.inputNode.removeTap(onBus: 0)
        self.engine = nil
        #if os(iOS)
            do {
                try AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
            } catch {
                Self.log.warning("audio session did not deactivate: \(String(describing: error), privacy: .public)")
            }
        #endif
    }

    private static func startedEngine(feeding request: SFSpeechAudioBufferRecognitionRequest) throws -> AVAudioEngine {
        #if os(iOS)
            let session = AVAudioSession.sharedInstance()
            try session.setCategory(.record, mode: .measurement, options: .duckOthers)
            try session.setActive(true, options: .notifyOthersOnDeactivation)
        #endif
        let engine = AVAudioEngine()
        let input = engine.inputNode
        // The request is built to take buffers from the audio thread (Speech framework docs, "Recognizing speech in
        // live audio"); nothing else touches it while the tap runs.
        nonisolated(unsafe) let sink = request
        input.installTap(onBus: 0, bufferSize: 1024, format: input.outputFormat(forBus: 0)) { buffer, _ in
            sink.append(buffer)
        }
        engine.prepare()
        try engine.start()
        return engine
    }

    private static func microphoneAllowed() async -> Bool {
        #if os(iOS)
            await AVAudioApplication.requestRecordPermission()
        #else
            await AVCaptureDevice.requestAccess(for: .audio)
        #endif
    }

    private static func speechAllowed() async -> Bool {
        await withCheckedContinuation { continuation in
            SFSpeechRecognizer.requestAuthorization { continuation.resume(returning: $0 == .authorized) }
        }
    }
}
