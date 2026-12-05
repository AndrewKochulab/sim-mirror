// SPDX-License-Identifier: Apache-2.0
//
// Motion Lab: a one-screen iOS app to prove `sim_motion` and the pressed-state step against.
//
// * "Press me" turns from blue to orange while a finger is on it: a pressed state a capture should show.
// * "Smooth" and "Janky" move a square across the screen, each frame driven from the main thread; Janky blocks the
//   main thread for 150 ms every 12th frame, so its square stands still mid-motion -- a hitch.
// * "Shift later" inserts a banner 900 ms after it is tapped, pushing the label below it down: a layout shift no
//   gesture caused.

import SwiftUI
import UIKit

@main
struct MotionLabApp: App {
    var body: some Scene {
        WindowGroup { LabScreen() }
    }
}

struct PressTint: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.title2.bold())
            .foregroundStyle(.white)
            .frame(width: 220, height: 64)
            .background(configuration.isPressed ? Color.orange : Color.blue)
            .clipShape(RoundedRectangle(cornerRadius: 14))
    }
}

/// Moves a value between 0 and 1 over `duration`, a step each displayed frame, on the main thread -- from wherever it
/// is to the other end, so a run never begins with a jump. Each frame's interval is written to Documents/frames.json
/// as the run ends, for a host to report as the app's own frame timings.
final class Mover: ObservableObject {
    @Published var progress: CGFloat = 0
    private var link: CADisplayLink?
    private var began: CFTimeInterval = 0
    private var last: CFTimeInterval = 0
    private var frame = 0
    private var janky = false
    private var from: CGFloat = 0
    private var to: CGFloat = 1
    private var intervals: [Double] = []
    private let duration: CFTimeInterval = 1.2

    func start(janky: Bool) {
        link?.invalidate()
        self.janky = janky
        from = progress
        to = progress < 0.5 ? 1 : 0
        frame = 0
        intervals = []
        began = CACurrentMediaTime()
        last = began
        let link = CADisplayLink(target: self, selector: #selector(step))
        link.add(to: .main, forMode: .common)
        self.link = link
    }

    @objc private func step() {
        frame += 1
        if janky && frame % 12 == 0 {
            Thread.sleep(forTimeInterval: 0.15)
        }
        let now = CACurrentMediaTime()
        intervals.append((now - last) * 1000)
        last = now
        let done = min(1, (now - began) / duration)
        progress = from + (to - from) * CGFloat(done)
        if done >= 1 {
            link?.invalidate()
            link = nil
            write()
        }
    }

    private func write() {
        let janky = intervals.filter { $0 > 1000.0 / 60 * 1.5 }.count
        let said: [String: Any] = ["source": "motion-lab", "frames": intervals.count, "janky_frames": janky,
                                   "frame_ms": intervals]
        guard let folder = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask).first,
              let data = try? JSONSerialization.data(withJSONObject: said) else { return }
        try? data.write(to: folder.appendingPathComponent("frames.json"))
    }
}

struct LabScreen: View {
    @StateObject private var mover = Mover()
    @State private var banner = false

    var body: some View {
        VStack(spacing: 24) {
            Text("Motion Lab").font(.largeTitle.bold()).padding(.top, 40)
            Button("Press me") {}
                .buttonStyle(PressTint())
                .accessibilityIdentifier("press-me")
            HStack(spacing: 16) {
                Button("Smooth") { mover.start(janky: false) }.accessibilityIdentifier("smooth")
                Button("Janky") { mover.start(janky: true) }.accessibilityIdentifier("janky")
                Button("Shift later") {
                    banner = false
                    DispatchQueue.main.asyncAfter(deadline: .now() + 0.9) { banner = true }
                }
                .accessibilityIdentifier("shift-later")
            }
            .font(.title3)
            GeometryReader { geometry in
                RoundedRectangle(cornerRadius: 8)
                    .fill(Color.purple)
                    .frame(width: 60, height: 60)
                    .offset(x: mover.progress * (geometry.size.width - 60))
                    .accessibilityElement()
                    .accessibilityLabel("square")
                    .accessibilityIdentifier("square")
            }
            .frame(height: 60)
            .padding(.horizontal, 20)
            if banner {
                Text("A banner arrived late")
                    .frame(maxWidth: .infinity, minHeight: 120)
                    .background(Color.yellow)
                    .accessibilityIdentifier("banner")
            }
            Text("Shifted label")
                .font(.title3)
                .padding(12)
                .background(Color.green.opacity(0.4))
                .accessibilityIdentifier("shifted-label")
            Spacer()
        }
    }
}
