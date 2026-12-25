export function DocumentPreview({
  id,
  filename,
  contentType,
  base = "/documents",
}: {
  id: string;
  filename: string;
  contentType: string;
  base?: string;
}) {
  const url = `/api/v1${base}/${id}/file`;
  return (
    <div className="flex flex-col gap-2">
      <a href={url} target="_blank" rel="noreferrer" className="self-start text-sm underline">
        Open file in a new tab
      </a>
      {contentType.startsWith("image/") ? (
        // eslint-disable-next-line @next/next/no-img-element -- a private file, not to be optimised
        <img src={url} alt={filename} className="max-w-full rounded border" />
      ) : (
        // Without the thumbnail panel, fitted to width, so the page is readable beside the form.
        <iframe src={`${url}#navpanes=0&view=FitH`} title={filename} className="h-[75vh] w-full rounded border" />
      )}
    </div>
  );
}
