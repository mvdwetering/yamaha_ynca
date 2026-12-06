"""Config flow for Yamaha (YNCA) integration."""

from __future__ import annotations

import re
from typing import Any

from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector
import probatio

import ynca

from .const import (
    CONF_HOST,
    CONF_PORT,
    CONF_SERIAL_URL,
    DATA_MODELNAME,
    DATA_ZONES,
    DOMAIN,
    LOGGER,
)
from .options_flow import OptionsFlowHandler

STEP_ID_SERIAL = "serial"
STEP_ID_NETWORK = "network"
STEP_ID_ADVANCED = "advanced"
SERIALX_URL_HANDLERS_LINK = "https://puddly.github.io/serialx"


def get_serial_url_schema(user_input: dict[str, Any]) -> probatio.Schema:
    return probatio.Schema(
        {
            probatio.Required(
                CONF_SERIAL_URL,
                default=user_input.get(CONF_SERIAL_URL, probatio.UNDEFINED),
            ): str
        }
    )


def get_serial_port_schema(user_input: dict[str, Any]) -> probatio.Schema:
    return probatio.Schema(
        {
            probatio.Required(
                CONF_SERIAL_URL,
                default=user_input.get(CONF_SERIAL_URL, probatio.UNDEFINED),
            ): selector.SerialPortSelector()
        }
    )


def get_network_schema(user_input: dict[str, Any]) -> probatio.Schema:
    return probatio.Schema(
        {
            probatio.Required(
                CONF_HOST, default=user_input.get(CONF_HOST, probatio.UNDEFINED)
            ): str,
            probatio.Required(CONF_PORT, default=user_input.get(CONF_PORT, 50000)): int,
        }
    )


async def validate_input(
    hass: HomeAssistant, data: dict[str, Any]
) -> ynca.YncaConnectionCheckResult:
    """Validate if the user input allows us to connect.

    Data has the keys from STEP_USER_DATA_SCHEMA with values provided by the user.
    """

    def validate_connection(serial_url: str) -> ynca.YncaConnectionCheckResult:
        return ynca.YncaApi(serial_url).connection_check()

    return await hass.async_add_executor_job(validate_connection, data[CONF_SERIAL_URL])


class YamahaYncaConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Yamaha (YNCA)."""

    # When updating also update the one used in `create_mock_config_entry` for tests
    VERSION = 7
    MINOR_VERSION = 8

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlowHandler:
        return OptionsFlowHandler(config_entry)

    async def async_step_user(
        self, _user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial step."""
        return self.async_show_menu(
            step_id="user",
            menu_options=[STEP_ID_SERIAL, STEP_ID_NETWORK, STEP_ID_ADVANCED],
        )

    async def async_try_connect(
        self,
        step_id: str,
        data_schema: probatio.Schema,
        user_input: dict[str, Any],
    ) -> ConfigFlowResult:
        self._async_abort_entries_match({CONF_SERIAL_URL: user_input[CONF_SERIAL_URL]})

        errors = {}
        try:
            check_result = await validate_input(self.hass, user_input)
        except ynca.YncaConnectionError as e:
            LOGGER.exception("Connection error during connection check: %s", e)
            errors["base"] = "connection_error"
        except ynca.YncaConnectionFailed as e:
            LOGGER.exception("Connection failed during connection check: %s", e)
            errors["base"] = f"connection_failed_{step_id}"
        except Exception:  # noqa: BLE001
            LOGGER.exception("Unhandled exception during connection.")
            errors["base"] = "unknown"
        else:
            data = {
                CONF_SERIAL_URL: user_input[CONF_SERIAL_URL],
                DATA_MODELNAME: check_result.modelname,
                DATA_ZONES: check_result.zones,
            }

            if self.source == SOURCE_RECONFIGURE:
                reconfigure_entry = self._get_reconfigure_entry()
                return self.async_update_reload_and_abort(
                    reconfigure_entry,
                    data_updates=data,
                    reload_even_if_entry_is_unchanged=False,
                )

            return self.async_create_entry(title=check_result.modelname, data=data)

        return self.async_show_form(
            step_id=step_id,
            data_schema=data_schema,
            errors=errors,
            description_placeholders=(
                {"serialx_url_handlers_link": SERIALX_URL_HANDLERS_LINK}
                if step_id == STEP_ID_ADVANCED
                else None
            ),
        )

    async def async_step_serial(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is None:
            serial_url = None
            if self.source == SOURCE_RECONFIGURE:
                reconfigure_entry = self._get_reconfigure_entry()
                serial_url = reconfigure_entry.data.get(CONF_SERIAL_URL)

            return self.async_show_form(
                step_id=STEP_ID_SERIAL,
                data_schema=get_serial_port_schema(
                    {CONF_SERIAL_URL: serial_url}
                    if serial_url and not serial_url.startswith("socket://")
                    else {}
                ),
            )

        return await self.async_try_connect(
            STEP_ID_SERIAL, get_serial_port_schema(user_input), user_input
        )

    async def async_step_network(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is None:
            data = {}
            if self.source == SOURCE_RECONFIGURE:
                reconfigure_entry = self._get_reconfigure_entry()
                # Get HOST and PORT from socket://HOST:PORT
                if m := re.match(
                    r"socket://(?P<host>.+):(?P<port>\d+)",
                    reconfigure_entry.data[CONF_SERIAL_URL],
                ):
                    data[CONF_HOST] = m.group("host")
                    data[CONF_PORT] = int(m.group("port"))

            return self.async_show_form(
                step_id=STEP_ID_NETWORK, data_schema=get_network_schema(data)
            )

        connection_data = {
            CONF_SERIAL_URL: f"socket://{user_input[CONF_HOST]}:{user_input[CONF_PORT]}"
        }
        return await self.async_try_connect(
            STEP_ID_NETWORK, get_network_schema(user_input), connection_data
        )

    async def async_step_advanced(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is None:
            return self.async_show_form(
                step_id=STEP_ID_ADVANCED,
                data_schema=get_serial_url_schema(
                    {
                        CONF_SERIAL_URL: self._get_reconfigure_entry().data.get(
                            CONF_SERIAL_URL
                        )
                    }
                    if self.source == SOURCE_RECONFIGURE
                    else {}
                ),
                description_placeholders={
                    "serialx_url_handlers_link": SERIALX_URL_HANDLERS_LINK
                },
            )

        return await self.async_try_connect(
            STEP_ID_ADVANCED, get_serial_url_schema(user_input), user_input
        )

    async def async_step_reconfigure(
        self, _user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self.async_step_user()
