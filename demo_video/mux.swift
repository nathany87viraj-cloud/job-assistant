// Puts an audio track (m4a/AAC) under a video (mp4) without re-encoding the picture.
// Usage: swift mux.swift <video.mp4> <audio.m4a> <out.mp4>
import AVFoundation

let a = CommandLine.arguments
let video = AVURLAsset(url: URL(fileURLWithPath: a[1]))
let audio = AVURLAsset(url: URL(fileURLWithPath: a[2]))
let out = URL(fileURLWithPath: a[3])
try? FileManager.default.removeItem(at: out)

let comp = AVMutableComposition()
let sem = DispatchSemaphore(value: 0)
Task {
    let vTrack = try await video.loadTracks(withMediaType: .video).first!
    let aTrack = try await audio.loadTracks(withMediaType: .audio).first!
    let dur = try await video.load(.duration)
    let range = CMTimeRange(start: .zero, duration: dur)
    try comp.addMutableTrack(withMediaType: .video, preferredTrackID: kCMPersistentTrackID_Invalid)!.insertTimeRange(range, of: vTrack, at: .zero)
    try comp.addMutableTrack(withMediaType: .audio, preferredTrackID: kCMPersistentTrackID_Invalid)!.insertTimeRange(range, of: aTrack, at: .zero)
    let ex = AVAssetExportSession(asset: comp, presetName: AVAssetExportPresetPassthrough)!
    ex.outputURL = out
    ex.outputFileType = .mp4
    await ex.export()
    print(ex.status == .completed ? "✓ wrote \(out.path)" : "✗ \(String(describing: ex.error))")
    sem.signal()
}
sem.wait()
