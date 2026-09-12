/** Browser-only preferences, scoped to this video. No customer identity is inferred. */
type Store = Pick<Storage, "getItem" | "setItem"> | undefined;
export const GUIDE_VIDEO_ID = "742ZIBOSYqs";
export const GUIDE_CLICK_KEY = `cc:order-guide:clicked:${GUIDE_VIDEO_ID}`;
export const GUIDE_VISIT_KEY = `cc:order-guide:visit:${GUIDE_VIDEO_ID}`;

function read(store: Store, key: string) {
  try { return store?.getItem(key); } catch { return null; }
}

export function guideClicked(store: Store): boolean {
  return read(store, GUIDE_CLICK_KEY) === "1";
}

export function guideShownThisVisit(store: Store, visitId: string): boolean {
  return read(store, GUIDE_VISIT_KEY) === visitId;
}

export function recordGuideShown(store: Store, visitId: string): void {
  try { store?.setItem(GUIDE_VISIT_KEY, visitId); } catch { /* Caller retains in-memory fallback. */ }
}

export function recordGuideClick(store: Store): void {
  try { store?.setItem(GUIDE_CLICK_KEY, "1"); } catch { /* Caller retains in-memory fallback. */ }
}
