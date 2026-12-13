/**
 * A map in a screen frame, in Chromium, Firefox and WebKit (STU-MAPS MAPS-1a done-when 4, task 6291).
 *
 *   npx playwright test -c e2e/maps-browsers.config.ts
 *
 * The body is `studioMapFrame.ts`, the same as the `ci` spec `e2e/studio-map-frame.spec.ts`. The config sets the
 * SwiftShader arguments for Chromium, so this file adds none. Advisory: pr-check runs Chromium only.
 */
import { defineStudioMapFrameTests } from "./studioMapFrame";

defineStudioMapFrameTests({ webgl: false });
