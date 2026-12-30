# Gift Simulation → OBS Overlay Fix

The Dashboard's offline gift simulator originally called only `/api/test`, which runs the Minecraft command mapping. It did not send an event to the Public Gift Overlay.

The updated dashboard now sends the selected gift to both the legacy Minecraft simulation endpoint and `/api/gift-overlay/test`. The overlay endpoint resolves the selected gift's saved Gift Icon rule, sends its icon/custom text/information/sender/animation/duration to the Worker, and reports how many OBS Browser Sources were connected at send time.

For the Gift Icon to appear, the selected gift must have **Enable Gift Icon** switched on in Gift Rules → Edit Gift, and the Public Overlay URL must be registered. Keep the matching Public Overlay URL open in an active OBS Browser Source while testing.

No Cloudflare Worker change is required for this fix; it uses the existing `/api/push/:id` Worker endpoint.
