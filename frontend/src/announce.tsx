/**
 * Screen-reader announcements (M1c, `page.announce` in Python).
 *
 * Announcements are one-shot *effects* sent by the server alongside a
 * tree reply, like toasts — but with no visual presence. The app
 * shell keeps the latest message per politeness and renders it into
 * a visually hidden live region: polite messages use `role="status"`,
 * assertive ones `role="alert"`.
 *
 * Each message carries a client-side id used as the React key, so
 * announcing the same text twice replaces the node and is announced
 * again (a live region whose text does not change stays silent).
 * The last message stays in the region; it is never cleared on a
 * timer, because clearing can cut off a slow screen reader.
 */

export interface Announcement {
  /** Client-side identity; changes on every announcement. */
  id: number;
  message: string;
}

export function AnnounceRegion({
  polite,
  assertive,
}: {
  polite: Announcement | null;
  assertive: Announcement | null;
}) {
  return (
    <>
      <div className="zv-visually-hidden" role="status">
        {polite && <span key={polite.id}>{polite.message}</span>}
      </div>
      <div className="zv-visually-hidden" role="alert">
        {assertive && <span key={assertive.id}>{assertive.message}</span>}
      </div>
    </>
  );
}
