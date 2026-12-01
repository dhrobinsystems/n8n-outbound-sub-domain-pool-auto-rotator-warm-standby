# Disclaimer

This software, workflow configuration, sample data, and documentation are provided **"as is"** and **"as available"**, without warranty of any kind, express or implied, including but not limited to the warranties of merchantability, fitness for a particular purpose, and non-infringement.

## Operational & Deliverability Risk

* **Email deliverability is not guaranteed:** Automatically rotating sub-domains, promoting warm-standby domains, or remapping mailboxes does not guarantee inbox placement, sender reputation recovery, or compliance with mailbox provider policies (such as Gmail, Microsoft/Outlook, or Yahoo sender requirements).
* **Live mutations affect production traffic:** Enabling live mutations (`DRY_RUN=false` and `ALLOW_LIVE_MUTATIONS=true`) or connecting `live_api` mode can modify active campaign routing, sending caps, and domain states in external platforms. Always test thoroughly in dry-run/sandbox environments first and verify rollback behavior before enabling live changes.
* **No legal, compliance, or anti-spam advice:** Nothing in this repository constitutes legal, regulatory, or compliance advice regarding unsolicited commercial email laws (such as CAN-SPAM, GDPR, CASL, or regional equivalents). You are solely responsible for ensuring your outbound campaigns, list hygiene, consent/opt-out handling, and sending practices comply with applicable laws and provider terms of service.

## Limitation of Liability

In no event shall the authors or contributors be liable for any claim, damages, lost revenue, reputation harm, account suspension, or other liability, whether in an action of contract, tort, or otherwise, arising from, out of, or in connection with the use or inability to use this workflow or its accompanying files.