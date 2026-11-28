"""Native adapter boundary. Do not mistake inventory deltas for saved receipts."""

from .core import IntegrationError, BUILD


class NativeAdapter:
    def __init__(self, game):
        self.game = game

    async def bind(self, binding, contract):
        status = await self.game.call("oot_ap_read")
        if status.get("build") != BUILD:
            raise IntegrationError("Unsupported game build")
        required = set(contract["required_capabilities"])
        if not required <= set(status.get("capabilities", [])):
            raise IntegrationError(
                "Native reward interception and save-bound receipts are not implemented in this build. No items or checks sent."
            )
        # A future native implementation must verify the overlay, save identity,
        # seed/slot binding and grant receipts together. Protocol 1 cannot do this.
        raise IntegrationError(
            "Native transaction handshake awaits implementation and game validation"
        )

    async def snapshot(self):
        raise IntegrationError("Native transaction adapter unavailable")

    async def deliver(self, index, payload):
        raise IntegrationError("Native transaction adapter unavailable")

    async def receipt(self, index):
        raise IntegrationError("Native transaction adapter unavailable")
