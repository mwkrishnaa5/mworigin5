export function safeInternalPath(
  candidate: string | null | undefined,
  fallback: string,
): string {
  const path = candidate?.trim() ?? ''
  if (
    !path.startsWith('/') ||
    path.startsWith('//') ||
    /[\\\u0000-\u001f\u007f]/.test(path)
  ) {
    return fallback
  }
  return path
}
