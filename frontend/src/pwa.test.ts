import { describe, expect, it } from "vitest";
import indexHtml from "../index.html?raw";
import manifestText from "../public/manifest.webmanifest?raw";

const manifest = JSON.parse(manifestText);
const icons = Object.keys(
  import.meta.glob("../public/icons/*", { query: "?url" })
);

describe("web app manifest", () => {
  it("meets the Chromium install criteria", () => {
    expect(manifest.name).toBe("chassis");
    expect(manifest.display).toBe("standalone");
    expect(manifest.start_url).toBe("/");
    const sizes = manifest.icons.map((icon: { sizes: string }) => icon.sizes);
    expect(sizes).toContain("192x192");
    expect(sizes).toContain("512x512");
  });

  it("keeps one app identity and leaves tabs to chassis, not to the browser", () => {
    expect(manifest.id).toBe("/");
    expect(manifest.scope).toBe("/");
    expect(manifest.display_override).toBeUndefined();
    expect(manifest.tab_strip).toBeUndefined();
    expect(manifest.launch_handler.client_mode).toContain("navigate-existing");
  });

  it("points to icons that exist", () => {
    for (const icon of manifest.icons as { src: string }[]) {
      expect(icons, icon.src).toContain(`../public${icon.src}`);
    }
  });

  it("is linked from index.html with credentials, since the app sits behind a cookie", () => {
    expect(indexHtml).toMatch(
      /rel="manifest"[^>]*href="\/manifest\.webmanifest"[^>]*crossorigin="use-credentials"/
    );
    expect(indexHtml).toContain('name="theme-color"');
  });
});
