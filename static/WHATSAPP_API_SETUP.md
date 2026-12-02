# Setup WhatsApp Business Cloud API

The WhatsApp reminder page can send queued messages through Meta's official Cloud API. Keep tokens only in server environment variables; never put them in templates, JavaScript, or chat.

## Values to configure

Copy `.env.example` to `.env` for Docker Compose, then set:

- `WHATSAPP_ACCESS_TOKEN`: a server-side access token with `whatsapp_business_messaging` permission.
- `WHATSAPP_PHONE_NUMBER_ID`: the **Phone Number ID** shown by Meta. This is not the visible phone number `+6285183095344`.
- `WHATSAPP_GRAPH_API_VERSION`: defaults to `v26.0`; keep it on a supported Graph API version.
- `WHATSAPP_WEBHOOK_VERIFY_TOKEN`: a long random value you choose and also enter in Meta's webhook setup.
- `WHATSAPP_APP_SECRET`: the Meta app secret, used to check webhook signatures.
- `WHATSAPP_SENDER_PHONE`: the registered business display number, default `+6285183095344`.

`WHATSAPP_SENDER_PHONE` is only the display label. Meta sends from the business phone represented by `WHATSAPP_PHONE_NUMBER_ID`; make sure that ID belongs to the registered `+6285183095344` number.

In Meta for Developers, create a Business app, add the WhatsApp product, register and verify the sender number, and grant the system user access to the WhatsApp Business Account. For initial testing Meta can provide a temporary token and test number; production sending requires the business number and a suitable long-lived system-user token.

## Delivery status webhook

The app exposes `GET` and `POST /webhooks/whatsapp`. Set the callback URL to `https://YOUR-DOMAIN/webhooks/whatsapp`, use the same `WHATSAPP_WEBHOOK_VERIFY_TOKEN`, and subscribe to the `messages` webhook field. The endpoint requires HTTPS and verifies `X-Hub-Signature-256` using `WHATSAPP_APP_SECRET`.

Messages accepted by the API are marked `Diterima Meta`. Meta webhooks can then update the row to `Terkirim`, `Dibaca`, or `Gagal`. A local-only address such as `localhost` or a LAN IP cannot receive Meta webhooks; deploy behind a public HTTPS domain for delivery receipts.

If the app stops while saving a send result, the row is marked `Hasil pengiriman belum diketahui` after ten minutes. Check the message in Meta before creating a replacement; the app will not retry an uncertain send automatically, to avoid sending duplicates.

## Sending rules

This implementation sends text messages. Free-form text is subject to WhatsApp's customer-service messaging window. Business-initiated reminders outside that window generally need an approved WhatsApp message template; an API rejection appears in the row as `Gagal` with Meta's error. Create and approve the template in WhatsApp Manager before using it for outbound reminders.

After setting environment variables, restart the application. Future saved schedules are dispatched by the app process; leave that process running. A retry of a failed row sends it immediately when you choose **Kirim sekarang via API**.

When running `python app.py` directly, Python does not read `.env` automatically. Set the variables in the Windows user environment or your VS Code launch configuration, then restart the process. Never commit the real `.env` file.

Meta references:

- [Cloud API getting started](https://developers.facebook.com/docs/whatsapp/cloud-api/get-started/)
- [Send messages](https://developers.facebook.com/docs/whatsapp/cloud-api/guides/send-messages/)
- [Webhooks](https://developers.facebook.com/docs/whatsapp/cloud-api/webhooks/)
- [Message templates](https://developers.facebook.com/docs/whatsapp/business-management-api/message-templates/)
