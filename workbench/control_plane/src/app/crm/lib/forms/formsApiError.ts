// The error of the forms API. `code` lets the editor say a plain thing for a
// name clash and keep the member's edits on any other refusal.
export type FormsApiErrorCode = "name_clash" | "refused" | "not_found" | "failed";

export class FormsApiError extends Error {
  readonly code: FormsApiErrorCode;
  constructor(code: FormsApiErrorCode, message: string) {
    super(message);
    this.name = "FormsApiError";
    this.code = code;
  }
}
