/**
 * A map in a screen frame, in the `ci` project of pr-check (STU-MAPS MAPS-1a done-when 3, task 6291).
 *
 * The body is `e2e/maps/studioMapFrame.ts`. `e2e/maps/studio-map-frame.browsers.ts` runs the same body in Firefox and
 * WebKit (done-when 4). The `ci` project has no SwiftShader, so this file sets the launch arguments of the spike and
 * keeps `PLAYWRIGHT_EXECUTABLE_PATH`.
 */
import { defineStudioMapFrameTests } from "./maps/studioMapFrame";

defineStudioMapFrameTests({ webgl: true });
