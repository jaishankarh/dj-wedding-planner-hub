export type UploadForm = { url: string; fields: Record<string, string>; expires_at: number };

// The one place besides api.ts that sends a request: a file goes straight to the storage provider's upload form
// (the public bucket), which the API handed out; it is never an API call (no /api path, no session cookie).
// `api.test.ts` allows XMLHttpRequest only in this file.
/** The browser's direct upload to the storage form: a plain multipart POST (not the API wrapper), with progress. */
export function uploadToStorage(form: UploadForm, file: File, onProgress: (percent: number) => void): Promise<boolean> {
  return new Promise((resolve) => {
    const data = new FormData();
    for (const [name, value] of Object.entries(form.fields)) data.append(name, value);
    data.append("file", file); // the file is the last field
    const request = new XMLHttpRequest();
    request.open("POST", form.url);
    request.upload.onprogress = (e) => e.lengthComputable && onProgress(Math.round((e.loaded / e.total) * 100));
    request.onload = () => resolve(request.status >= 200 && request.status < 300);
    request.onerror = () => resolve(false);
    request.send(data);
  });
}

