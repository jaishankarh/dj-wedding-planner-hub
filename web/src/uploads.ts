// The one browser-upload cap (ADR-033): every file goes through the API, at most 4 MB. The API's `uploads.MAX_UPLOAD_BYTES`
// is the same number (a test keeps them equal). Lambda's 6 MB request limit counts the body after base64 encoding.
export const MAX_UPLOAD_BYTES = 4 * 1024 * 1024;

/** The plain message for a file over the cap: what to do instead (a link), never the file's name. */
export const TOO_LARGE_TEXT =
  "That file is over 4 MB, so it can't be uploaded here. Add videos and albums as an External Link (Photo Album or Live Stream) instead, or make the file smaller.";

/** Is this file over the cap? Check before sending anything. */
export function tooLarge(file: { size: number }): boolean {
  return file.size > MAX_UPLOAD_BYTES;
}
