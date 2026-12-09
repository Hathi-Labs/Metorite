/**
 * The slides of a deck, as the gateway sends them (FV-2, task 5764). The
 * server parses (`attachment_text.extract_slides`) and cuts the answer to the
 * first 200 slides. This file holds the shape and the words of a cut.
 */

export interface SlideParagraph {
  text: string;
  /** The bullet level, 0 to 8. */
  level: number;
}

export interface SlideData {
  number: number;
  /** The first line of text of the slide, or "". */
  title: string;
  paragraphs: SlideParagraph[];
  notes: string[];
}

export interface SlidesAnswer {
  slides: SlideData[];
  /** The slide count of the deck. */
  total: number;
  /** A reader cap ended the read early, so the deck may hold more. */
  stopped: boolean;
}

/** The note above the slides when the preview cut some, or `null`. */
export function slidesCutNote(answer: SlidesAnswer): string | null {
  const shown = answer.slides.length;
  if (answer.total > shown) {
    return `Showing the first ${shown.toLocaleString("en-US")} of ${answer.total.toLocaleString("en-US")} slides. Download the file to see all of it.`;
  }
  if (answer.stopped) {
    return "This deck is larger than the reader takes, so some slides or text may be missing. Download the file to see all of it.";
  }
  return null;
}
