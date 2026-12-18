import { registry } from "@web/core/registry";

export const partnerCodeService = {
    start() {
        return {
            normalize(code) {
                return (code || "").trim().toUpperCase();
            },
        };
    },
};

registry.category("services").add("psae_partner_code", partnerCodeService);
