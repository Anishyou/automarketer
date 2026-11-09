import { API_URL } from "./client";

// POSTs a multipart form with XMLHttpRequest, the one browser API that reports upload progress
// (fetch does not). No session cookie is sent unless `withCredentials` (signed-in routes);
// aborting `signal` stops the upload and rejects.
export function upload(
  path: string,
  form: FormData,
  onProgress: (percent: number) => void,
  withCredentials = false,
  signal?: AbortSignal,
): Promise<{ status: number; body: unknown }> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    signal?.addEventListener("abort", () => xhr.abort());
    xhr.onabort = () => reject(new Error("upload aborted"));

    xhr.open("POST", API_URL + path);
    xhr.withCredentials = withCredentials;
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) onProgress(Math.round((e.loaded / e.total) * 100));
    };
    xhr.onload = () => {
      let body: unknown = null;
      try {
        body = JSON.parse(xhr.responseText);
      } catch {}
      resolve({ status: xhr.status, body });
    };
    xhr.onerror = () => reject(new Error("upload failed"));
    xhr.send(form);
  });
}
