export function isSafeUrl(url: string): boolean {
  try {
    const parsed = new URL(url);
    return parsed.protocol === 'http:' || parsed.protocol === 'https:';
  } catch {
    return false;
  }
}

/** Returns the lower-cased hostname for an http(s) URL, or null when invalid. */
export function getHostname(url: string | undefined | null): string | null {
  if (!url) return null;
  try {
    const parsed = new URL(url);
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') return null;
    return parsed.hostname.toLowerCase();
  } catch {
    return null;
  }
}

function matchesDomain(hostname: string, domain: string): boolean {
  return hostname === domain || hostname.endsWith(`.${domain}`);
}

// Mirrors the backend's strict hostname check (is_wikipedia_url) so the UI
// never claims a page will use specialised handling when the backend won't.
export function isWikipediaUrl(url: string | undefined | null): boolean {
  const hostname = getHostname(url);
  return hostname !== null && matchesDomain(hostname, 'wikipedia.org');
}

export function isYouTubeUrl(url: string | undefined | null): boolean {
  const hostname = getHostname(url);
  if (!hostname) return false;
  return (
    matchesDomain(hostname, 'youtube.com') ||
    matchesDomain(hostname, 'youtu.be') ||
    matchesDomain(hostname, 'youtube-nocookie.com')
  );
}
