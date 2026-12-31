"""The shell's own routes (`project-docs/specs/navigation_shell.md`).

One router. `search` declares it and serves tier 1, `intent` adds tier 2 to
it, `needs` adds the needs feed (§7.2), `feed` adds My Day's feed
(`my_day_feed.md` §14.1a), `prefs` adds My Day's feed preferences
(`my_day_feed.md` §13.3), `state` adds the card state write (§6.8), and
`feed_measure` adds the measure read of `decide` (§10.9 item 10). `item_chat`
adds the door to the one chat of an item (`proactive_reach.md` §19.1). `open_item`
adds the door of a link in a Reach message (§9.4). `manifest`
adds the resolved shell manifest (`package_host.md` §5.2). `setup` adds the setup steps of the member (`onboarding.md` §7.1)
and the setup list of the company (`personalization.md` §18.15). `waiting` adds the
read seam of "Waiting" (`waiting_on_me.md` §7.3). `package_host.shell_layout`
adds the org default of the layout (`package_host.md` §9.1). Importing `intent`,
`manifest`, `needs`, `feed`, `prefs`, `state`, `feed_measure` and `waiting` is
what registers their routes, so the imports stay. `feed` imports `needs`
itself, so the needs providers always register before the feed-only ones.
"""

from gateway.package_host import (
    shell_layout as _shell_layout,  # noqa: F401  (registers /shell/layout)
)
from gateway.routes.shell import feed as _feed  # noqa: F401  (registers /shell/feed)
from gateway.routes.shell import (  # noqa: F401  (registers /shell/feed/decide-measure)
    feed_measure as _feed_measure,
)
from gateway.routes.shell import intent as _intent  # noqa: F401  (registers /shell/intent)
from gateway.routes.shell import (  # noqa: F401  (registers /shell/feed/open-chat)
    item_chat as _item_chat,
)
from gateway.routes.shell import manifest as _manifest  # noqa: F401  (registers /shell/manifest)
from gateway.routes.shell import needs as _needs  # noqa: F401  (registers /shell/needs)
from gateway.routes.shell import (  # noqa: F401  (registers /shell/feed/open-item)
    open_item as _open_item,
)
from gateway.routes.shell import prefs as _prefs  # noqa: F401  (registers /shell/feed/prefs)
from gateway.routes.shell import setup as _setup  # noqa: F401  (registers /shell/setup)
from gateway.routes.shell import state as _state  # noqa: F401  (registers /shell/feed/state)
from gateway.routes.shell import waiting as _waiting  # noqa: F401  (registers /shell/waiting)
from gateway.routes.shell.search import router

__all__ = ["router"]
