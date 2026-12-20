# Plant Care Dashboard

## Language

PlantCare supports English and Hebrew on the dashboard and in Plant Doctor. When opened
through Home Assistant ingress, it follows the language selected for the Home Assistant
frontend and uses right-to-left layout for Hebrew. If no Home Assistant language is
available, it falls back to the browser language and then English. A Hebrew Doctor check
also asks the configured AI provider to return the assessment and care plan in Hebrew;
the diagnostic photo and result handling are otherwise unchanged.

This experimental release includes the local simulator and the first live Home
Assistant sensor synchronization milestone. In production, PlantCare reads only
the entities explicitly mapped to a plant and stores their normalized history in
its own local database.

## Installation

1. Add `https://github.com/Shandowww/plant-care` as a custom Home Assistant app
   repository.
2. Install **Plant Care Dashboard**.
3. Start the app and open it from the Home Assistant sidebar.
4. Add each plant by selecting its Home Assistant moisture sensor first.
   PlantCare preselects companion entities from the same device and suggests an
   editable plant name and Home Assistant area. Illuminance may be mapped from
   another sensor in the same area when the plant device does not provide it.
   Add an optional precise position such as “right side” or “beside the window”;
   this stays separate from the Home Assistant area and remains editable.
5. Optionally choose a private cover photo while adding the plant. It can be
   added, replaced, or removed later from **Details → Edit plant**.
6. Optional: configure Plant Doctor with your own Gemini or Cloudflare credentials
   as described below.
7. If the standalone LAN view is needed, create its password from the ingress
   session first.

### Alternative local Raspberry Pi installation

PlantCare can also be tested as a local Home Assistant app without installing
from GitHub:

1. Use an authenticated Home Assistant file-transfer method to copy the complete
   `plant-care` directory to `/addons/plant-care` on the Home Assistant host.
2. In Home Assistant, open **Settings → Apps → App store** and reload/check for
   updates from the store menu.
3. Open the **Local apps** section and select **Plant Care Dashboard**.
4. Install it, enable **Start on boot**, **Watchdog**, and **Show in sidebar**,
   then start it.
5. Open the app from the sidebar and add one test plant with its sensor mappings.
6. With the phone disconnected from home Wi-Fi, open Home Assistant through the
   Nabu Casa remote URL and confirm that the PlantCare sidebar entry opens.

Do not copy local development data, `.venv`, or `node_modules`; only the
`plant-care` app directory is needed. The first installation builds the aarch64
container on the Pi and can therefore take several minutes.

Mapped readings are synchronized every 30 seconds. Saving a mapping also asks
Home Assistant for an immediate refresh. The dashboard refreshes while it is
open, so the Home Assistant ingress and LAN views converge on the same database
state without a manual browser reload.

PlantCare uses SQLite WAL mode for concurrent dashboard reads and sensor writes.
WAL is configured once before the web server accepts requests; brief database
contention is retried automatically. A persistent synchronization storage error
is logged with its underlying driver reason without exposing credentials.
Valid readings are committed before stale-sensor actions are evaluated, so the
core dashboard continues updating if the optional monitoring phase encounters a
storage problem.

The app keeps Home Assistant's default AppArmor protection rather than replacing
it with a custom profile. Startup verifies that SQLite can acquire a write
transaction and create its required WAL sidecars before the health endpoint can
report ready.

The port mapped to internal `8098` is for the trusted home LAN only. Do not
port-forward it. Remote use must go through Home Assistant ingress and the
household's existing secure Home Assistant remote-access method.

All durable state is stored below `/data` and is included in Home Assistant
backups. The Home Assistant Supervisor token is injected at runtime and is not
stored in the repository.

## Private plant photos

Personal photos remain inside the PlantCare app data directory. Uploads are
limited to 10 MB and JPEG (including MPO multi-picture exports), PNG, WebP,
HEIC, HEIF, or AVIF input. Only the primary still image is used. PlantCare corrects orientation,
resizes the image to at most 2048 pixels on either side, strips embedded metadata,
and stores a private JPEG. A cover photo can be selected during plant creation;
replacing or removing it later is part of **Edit plant**, and cards and details
update automatically. On iPhone and iPad, the system picker offers the photo
library, camera, and files rather than opening the camera automatically.

## Optional Plant Doctor

The default Gemini 3.6 Flash request uses Google's `low` thinking level to reduce
latency while retaining the structured care plan. Other configured models keep
their provider defaults. This is not a guarantee that a busy service finishes
within PlantCare's 50-second total deadline (20 seconds before consented fallback).
If a check times out, include the `plant_doctor_gemini_attempt` log lines when
reporting it: they contain model, attempt, elapsed seconds, HTTP status (if any)
and outcome, never the key, photo, prompt or response. `cancelled` with no status
means no complete HTTP response arrived before cancellation; it does not prove
that the key is invalid or that Google did no processing.

Gemini HTTP 503 means Google is temporarily unavailable or overloaded, not a
reported credential or quota failure. PlantCare retries that explicit response
once after a short delay, within the existing overall deadline. Persistent 503s
show a specific message; retry later. Other errors are not automatically retried.
Retries may also count toward provider usage; the local counter still counts only
completed checks. No other provider receives the photo without fallback consent.

In Home Assistant, open **Settings → Apps → Plant Care Dashboard → Configuration**.
For Gemini, enter your own `gemini_api_key`, leave `doctor_provider: auto`, save,
and restart. Auto prefers Gemini when its key is configured; otherwise it keeps
using Cloudflare. `gemini_model` defaults to `gemini-3.6-flash` and can be changed
to another compatible image/structured-output Gemini model available to your account.
Explicit `doctor_provider: gemini` or `cloudflare` pins the provider; a missing
key does not silently switch providers.

After saving and restarting, open **PlantCare → Settings → Plant Doctor → Verify
Gemini setup**. This sends a metadata request for the configured model with the
server-held key. It sends no photo, notes or sensor data, does not generate an AI
assessment, and does not increment the local diagnosis count. A successful check
confirms key/model metadata access, not generation quota or image diagnosis quality.
It checks Gemini only, even if Cloudflare is selected for diagnoses. Missing keys,
rejected permissions, unavailable models, quota responses, timeouts and network
failures have separate results. Home Assistant's native add-on configuration form
does not support this custom action button, so the button lives inside PlantCare.

Use a current Google AI Studio **auth key**: Google's September 2026 transition
rejects standard keys. PlantCare sends the key via `x-goog-api-key`, compatible
with the documented auth-key request format. See [Google's key migration
instructions](https://ai.google.dev/gemini-api/docs/api-key). Never paste keys into
issue reports or commit them. A diagnosis timeout is not proof of an invalid key.

For Cloudflare, enter `cloudflare_account_id` and `cloudflare_api_token`.
Accept the terms for
`@cf/meta/llama-3.2-11b-vision-instruct` in the Cloudflare dashboard before the
first check.

Both API credentials are protected app options. They are read by the backend, not sent to
the browser, is not written to logs or audit records, and must never be committed
to Git. Every PlantCare installation uses its owner's credentials;
there is no shared PlantCare AI account.

For each check, PlantCare asks the user to take or choose a separate current
diagnostic photo and provide fresh consent. It does not use, replace, or store
the plant's cover photo for this purpose. It sends the selected provider a temporary
metadata-free copy resized to at most 1280 pixels, the plant identity,
area/precise position/exposure, the latest moisture, temperature, and
illuminance values, and a compact summary of up to seven days of local
soil-moisture readings, per-metric freshness and available drying context. Optional
“What changed?” notes can explain symptom onset, watering, movement or treatment.
Raw Home Assistant entity history is not sent.
On later checks it also sends at most five recent text-only assessment summaries,
recommendations, queue decisions, and outcomes. Previous diagnostic photos,
Home Assistant credentials, and entity IDs are not sent.

Successful assessments and their sensor snapshots are saved locally under
PlantCare's app data and included in Home Assistant backups. A user can decline
a recommendation or add it to the shared care queue, where it is labelled **AI
recommendation** and remains manually completable. On a later visit, an accepted
recommendation can be marked **Helped**, **Didn't help**, or **Not sure**. That
feedback helps the next assessment avoid repeating unsuccessful advice without
new evidence. AI output never changes care or controls devices by itself.

Each result separates identity confidence from care confidence, and includes
urgency, supporting evidence, immediate steps, things to avoid, expected improvement,
and when to reassess. Uncertain species identification still permits conditional
symptom guidance. A clear photo mismatch blocks adding its advice to the saved
plant's queue. Wilting alone is not treated as proof that more water is needed.
Watering instructions are provided only when supported; an empty watering plan
does not get replaced by generic watering advice. A suggested notification percentage is a
starting point to calibrate against that sensor, substrate, probe placement, and
pot; it is not treated as a universal watering threshold.

The consent screen also shows how many successful Plant Doctor checks this
PlantCare installation has completed since 00:00 UTC across providers. For Cloudflare it includes a reminder of
the 10,000-neuron daily free allocation and an approximate 10–50 neurons per
check. This is a local check count, not Cloudflare account-wide usage; activity
from other applications is visible only in the provider dashboard. Gemini results
show tokens, not neurons; account/model limits and billing must be checked in
Google AI Studio. Failed attempts can consume quota even when nothing is saved.

Optional `doctor_cloudflare_fallback: true` offers a separate, unchecked consent
box when both providers are configured. Only with that per-check permission can
a Gemini service/quota/format failure send the same photo/context to Cloudflare.
Uncertainty is not a failure and does not trigger fallback. Authentication/configuration
errors do not trigger it either. Results identify the actual provider and fallback use.
Shown usage covers the successful provider, not the failed primary attempt.

Google's unpaid API service may use submitted content to improve its products;
review [Google's terms](https://ai.google.dev/gemini-api/terms) before sharing photos.
Model support: [Gemini 3.6 Flash](https://ai.google.dev/gemini-api/docs/models/gemini-3.6-flash),
[structured output](https://ai.google.dev/gemini-api/docs/structured-output),
and [pricing/data use](https://ai.google.dev/gemini-api/docs/pricing).
Automated tests use mock providers; they do not establish live diagnostic accuracy.

On Cloudflare's Workers Free plan, requests stop with an error after the daily
allocation is exhausted and resume after the 00:00 UTC reset; they are not
silently slowed or charged. On Workers Paid, usage beyond the free allocation
can continue at Cloudflare's published rate. PlantCare identifies Cloudflare's
documented quota, capacity, rate-limit, authentication, model-access, and general
availability failures and displays a specific next step. A rejected token may
be expired, revoked, or missing Workers AI permission; PlantCare never logs or
returns the token itself.

## Sensor mapping

Open a plant, choose **Manage sensor mapping**, and select its moisture,
temperature, battery, and optional illuminance entities. Plant identity and
history stay in PlantCare: changing or deleting a Home Assistant entity only
marks the mapping unavailable and never deletes the plant.

New plants with mappings and later mapping changes are committed before the
backend requests an immediate reading refresh. If Home Assistant is temporarily
unavailable, the selected mapping stays saved and the regular background
synchronization retries automatically; the first sync never depends on the
browser remaining open.

`unknown`, `unavailable`, empty, non-numeric, wrong-unit, and out-of-range states
are not stored as measurements and do not overwrite the last known good value.
Repeated synchronization is idempotent using the Home Assistant update time.

On a plant card, select the temperature reading to reveal its typical normal
range. Identified plants use a species profile; unidentified plants show a
clearly labelled general indoor or outdoor fallback. These ranges are guidance
only and do not currently trigger care actions or notifications.

Select the moisture reading to reveal two starting monitoring thresholds using
the same species/fallback approach: a watering-check trigger and a prolonged-wet
trigger. These do not describe a universal healthy interval. Different sensors,
substrates, and probe positions can report different values for the same pot.
Open **Details → Edit plant → Moisture monitoring** to enable custom thresholds
for an individual plant or leave customization off to follow its species profile.

PlantCare creates a **Check soil moisture** action after three fresh readings at
or below the watering-check trigger. It asks for checks in several root-zone
locations before watering; the percentage alone never commands watering. A
single low reading marks the plant **Watch** while confirmation is pending. The
action completes automatically after the reading rises at least five percentage
points above the trigger.

When at least three readings remain at or above the prolonged-wet trigger for 24
hours, PlantCare creates **Help soil dry safely** with drainage, standing-water,
airflow, and inspection guidance. It completes automatically after the reading
falls five points below that trigger. The separate recovery boundaries prevent
repeated alerts when a reading moves back and forth near a threshold.

PlantCare's **Moisture** value means moisture in the potting medium. Some Home
Assistant plant probes classify that entity as `humidity`, which PlantCare also
accepts, but it is not the same as room relative humidity. This distinction is
especially important for orchids: their preferred air humidity does not define
a valid bark- or moss-moisture sensor percentage.

Plant Doctor receives the friendly, common, and scientific names saved for the
plant, together with the matching care profile. It is instructed to use that as
the working identification, mention the plant in its summary, compare available
sensor readings with the profile, and flag a photo that appears inconsistent
with the saved identity. If the species is not confirmed, it receives a clearly
labelled indoor, outdoor-container, or warm-growing-orchid fallback instead.

The bundled profiles use conservative household-growing guidance from sources
including university extension material and the American Orchid Society.
Temperature bands are species guidance. Soil values are deliberately labelled
as provisional monitoring triggers rather than universal targets: potting media,
sensor calibration, probe position, and plant growth all affect the percentage.

Plant details also include a bundled care guide. Identified plants receive a
different species-specific featured tip on each visit, with controls to shuffle
again or expand all tips. Unidentified plants receive clearly labelled general
indoor or outdoor container guidance until their species is entered.

## Sensor responsiveness and Home Assistant notifications

For moisture, PlantCare checks the latest Home Assistant report timestamp
(falling back to last_updated). A constant value, including 100%, is not alone a
sensor failure. No recent report for 72 hours creates a reporting warning that
clears after a fresh report. Temperature and illuminance still use value-change
timestamps. Battery values are excluded from unchanged-value monitoring.

### Per-pot drying tracking

High moisture alone no longer starts a fixed 24-hour alert. A rise of at least
15 percentage points into the wet band within 24 hours suggests watering and
shows **Recently watered** for 48 hours. It does not prove watering occurred.
Three complete observed cycles (from that rise back to the watering threshold
plus five points) establish a provisional median of the latest five cycles.
While still high, a cycle exceeding 1.5 times that median (minimum 72 hours)
prompts a drainage review. Gaps longer than 72 hours invalidate a pending cycle.
Learning uses up to 120 days of readings for the currently mapped sensor.

Before enough history exists, the app shows **Learning drying pattern**.
After 72 hours at or above the wet band with at least three recent readings and
less than a five-point decline, it shows **Still very wet**. This is an early
informational status only: it creates no action or notification and does not
diagnose overwatering. A meaningful decline, fewer fresh readings, or lower
moisture clears it.
An optional wet-duration timer in **Edit plant** can override the learned timer.
A 14-day high plateau still prompts review regardless of the baseline or custom
timer, to avoid calling a consistently poor drying pattern healthy. These are
trial monitoring heuristics, not species-specific root-health diagnoses. Wet
alerts require at least three readings; sensor values need local calibration.
Existing alerts from the old timer close automatically if no longer warranted.

The threshold can be changed from 24 to 720 hours under **Home Assistant →
Settings → Apps → Plant Care Dashboard → Configuration** using
`stale_sensor_hours`. The monitor uses 72 hours by default. Restart the app after
changing an app option.

`home_assistant_notifications` is enabled by default. A newly confirmed
low-moisture condition, prolonged-wet condition, battery below 10%, or
non-responsive sensor creates one persistent notification in Home Assistant
using the Supervisor token already injected into the app; no webhook, long-lived
access token, or Telegram setup is required. The notification contains a link
that opens PlantCare directly on the affected plant card. Recovery completes the
matching monitoring-managed action and dismisses its notification automatically.
If the Supervisor cannot provide the plant's navigation link, the alert still
sends without a link so that a temporary link lookup failure cannot block delivery.
Battery levels of 10% or higher are normal and clear existing battery alerts on
the next sensor sync. Delivery can be disabled in the same app configuration screen.

In **PlantCare → Settings → Home Assistant notifications**, select one or more
phones/tablets and press **Save notification recipients**. Devices are discovered
from Home Assistant's `notify.mobile_app_*` actions. Install/sign in to the Home
Assistant Companion app and allow notifications on each device first. Use
**Refresh devices** after registering a device.

Turn off **Also show in Home Assistant notification panel** to receive only mobile
push alerts. Selecting no devices and disabling the panel leaves alerts inside
PlantCare only. The add-on's `home_assistant_notifications` option remains the
master delivery switch; the simulator never sends notifications.

Selections are household-wide, stored in the persistent database, and apply to
new alerts without a restart. Existing alerts retain their original recipients
for retries and clearing. Delivery acknowledgements are saved per recipient, so
an unavailable device does not cause repeated sends to successful recipients.

Use **Send test to selected devices** to check mobile delivery immediately,
including before saving a selection. This sends a test to each selected device
without changing saved recipients or replaying existing care alerts. Results
distinguish requests accepted by Home Assistant from failed requests; acceptance
does not confirm that a phone displayed the notification. If an accepted test
does not appear, check the Companion app's notification permission and the
device's Focus / Do Not Disturb settings. For failures, check Home Assistant
logs and Companion app registration, refresh the device list, and retry.
Phone alerts use the same plant link and a stable tag; recovery requests clearing
on the original devices. iOS/Android restrictions may delay clearing, and the
plant deep link still needs verification on a real device via your HA connection.
No additional credentials are required. See the [Companion notification guide](https://companion.home-assistant.io/docs/notifications/notifications-basic/).

## Optional read-only ChatGPT access

Leave this switch off unless an administrator has prepared a separate OAuth client,
a private plant allowlist in `/data/secrets/chatgpt-policy.json` and a restricted HTTPS
gateway. Never expose the Home Assistant or LAN dashboard ports. See the
[configuration and revocation guide](https://github.com/Shandowww/plant-care/blob/main/docs/chatgpt-mcp.md).

After the administrator links your Home Assistant and Google accounts, open
**PlantCare → Settings → ChatGPT** inside Home Assistant. Select plants and
save, then connect PlantCare from ChatGPT using the listed Google account.
The shared LAN login cannot change access. Use **Revoke access** to stop new
plant queries immediately. Previously returned information remains in ChatGPT.
