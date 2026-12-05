// SPDX-License-Identifier: Apache-2.0
import Foundation
import os
import SimMirrorKit
import SwiftUI

/// A small app with the screens SimMirror reads badly from accessibility alone -- icon-only buttons, a card with a
/// tap gesture, an unlabeled switch, a hand-drawn control -- and SimMirrorKit started, so they read well.
@main
struct AppSDKApp: App {
    init() {
        SimMirror.register(describer: RatingControlDescriber())
        // SwiftUI's debug data is opt-in and read on iOS 26 only; launch with SIMMIRROR_SWIFTUI_DEBUG_DATA=1 to try it.
        let debugData = ProcessInfo.processInfo.environment["SIMMIRROR_SWIFTUI_DEBUG_DATA"] == "1"
        SimMirror.start(SimMirror.Options(swiftUIDebugData: debugData))
        // Launched with -timelineDemo, it logs an error and then crashes, a moment apart: what a step timeline
        // (`sim_act` with timeline: true) shows under the step that was playing.
        if ProcessInfo.processInfo.arguments.contains("-timelineDemo") {
            let log = Logger(subsystem: "io.github.andrewkochulab.simmirror.appsdk", category: "timeline-demo")
            DispatchQueue.main.asyncAfter(deadline: .now() + 2) {
                log.error("timeline demo: the request failed with status 500")
            }
            DispatchQueue.main.asyncAfter(deadline: .now() + 4) {
                fatalError("timeline demo: crashing on purpose")
            }
        }
    }

    var body: some Scene {
        WindowGroup {
            TabView {
                SwiftUIScreen()
                    .tabItem { Label("SwiftUI", systemImage: "swift") }
                TaggedScreen()
                    .tabItem { Label("Tagged", systemImage: "tag") }
                UIKitScreen()
                    .ignoresSafeArea()
                    .tabItem { Label("UIKit", systemImage: "square.stack.3d.up") }
            }
        }
    }
}
