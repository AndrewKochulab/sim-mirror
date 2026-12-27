// SPDX-License-Identifier: Apache-2.0
// A hybrid app's smallest form: one WKWebView, inspectable in a Debug build, showing a page with a paragraph clamped
// to two lines whose last word wraps out of sight, a control too small to tap, a row wider than the screen and a
// control another one covers -- what `sim_web` reads and `sim_audit` finds -- then a list whose rows each have a Remove,
// and a field that brings the keyboard up. More opens the tip, and says so in the console.
import UIKit
import WebKit

let page = """
<!doctype html>
<html><head><meta name="viewport" content="width=device-width, initial-scale=1">
<style>
  body { font: 17px -apple-system, system-ui; margin: 0; padding: 24px 16px; }
  h1 { font-size: 22px; margin: 0 0 12px; }
  .tip.open { display: block; }
  .tip { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden;
         width: 240px; line-height: 22px; }
  .row { display: flex; gap: 8px; margin-top: 16px; }
  .row button { flex: none; height: 44px; }
  #more { font-size: 12px; height: 24px; padding: 0 6px; margin-top: 12px; }
  .wide { width: 520px; height: 20px; background: #eee; margin-top: 16px; }
  .stack { position: relative; height: 60px; margin-top: 16px; }
  .stack button { position: absolute; left: 0; top: 0; width: 120px; height: 48px; }
  .stack .cover { position: absolute; left: 40px; top: 0; width: 160px; height: 48px; background: rgba(0,0,0,.08); }
</style></head>
<body>
  <h1>Clamped tip</h1>
  <p class="tip" id="tip">Pick a sample to look around: every change you make stays on this device and is gone when you leave the sample behind for good.</p>
  <button id="more">More</button>
  <div class="row"><button id="save">Save</button><button id="share">Share</button></div>
  <div class="wide" id="wide"></div>
  <div class="stack"><button id="hidden">Covered</button><div class="cover"></div></div>
  <ul><li>Milk <button>Remove</button></li><li>Bread <button>Remove</button></li></ul>
  <label>Note <input id="note"></label>
  <script>
    document.getElementById("more").addEventListener("click", () => {
      const tip = document.getElementById("tip");
      tip.classList.toggle("open");
      console.log("More tapped: the tip is " + (tip.classList.contains("open") ? "open" : "clamped"));
    });
    console.log("page ready");
  </script>
</body></html>
"""

final class ViewController: UIViewController {
    override func loadView() {
        let web = WKWebView(frame: .zero, configuration: WKWebViewConfiguration())
        #if DEBUG
            if #available(iOS 16.4, *) { web.isInspectable = true }
        #endif
        web.loadHTMLString(page, baseURL: nil)
        view = web
    }
}

final class AppDelegate: UIResponder, UIApplicationDelegate {
    var window: UIWindow?

    func application(
        _ application: UIApplication, didFinishLaunchingWithOptions options: [UIApplication.LaunchOptionsKey: Any]?
    ) -> Bool {
        let window = UIWindow(frame: UIScreen.main.bounds)
        window.rootViewController = ViewController()
        window.makeKeyAndVisible()
        self.window = window
        return true
    }
}

UIApplicationMain(CommandLine.argc, CommandLine.unsafeArgv, nil, NSStringFromClass(AppDelegate.self))
