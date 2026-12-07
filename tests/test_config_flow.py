"""Test the Yamaha (YNCA) config flow."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from unittest.mock import Mock, patch

from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType, InvalidData
from homeassistant.helpers import config_validation as cv
import probatio
import pytest

from custom_components import yamaha_ynca
from tests.conftest import setup_integration
import ynca

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant


async def test_menu_form(hass: HomeAssistant) -> None:
    """Test we get the menu form when initialized by user."""
    result = await hass.config_entries.flow.async_init(
        yamaha_ynca.DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] == FlowResultType.MENU
    assert result["menu_options"] == ["serial", "network"]


@pytest.mark.parametrize("port", [None, 12345])
async def test_network_connect(hass: HomeAssistant, port: int | None) -> None:
    result = await hass.config_entries.flow.async_init(
        yamaha_ynca.DOMAIN, context={"source": "network"}
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] is None
    fields = probatio.to_field_list(
        result["data_schema"], custom_serializer=cv.custom_serializer
    )
    assert fields[1]["type"] == "expandable"
    assert fields[1]["expanded"] is False
    assert fields[1]["default"] == {"port": 50000}
    user_input: dict[str, Any] = {yamaha_ynca.const.CONF_HOST: "hostname_or_ipaddress"}
    if port is not None:
        user_input["network_options"] = {yamaha_ynca.const.CONF_PORT: port}

    with (
        patch(
            "ynca.YncaApi.connection_check",
            return_value=ynca.YncaConnectionCheckResult("ModelName", ["ZONE3"]),
        ) as mock_setup,
        patch(
            "custom_components.yamaha_ynca.async_setup_entry",
            return_value=True,
        ) as mock_setup_entry,
    ):
        result2 = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            user_input,
        )
        await hass.async_block_till_done()

    assert result2["type"] == FlowResultType.CREATE_ENTRY
    assert result2["title"] == "ModelName"
    assert result2["data"] == {
        yamaha_ynca.const.CONF_SERIAL_URL: (
            f"socket://hostname_or_ipaddress:{port if port is not None else 50000}"
        ),
        yamaha_ynca.const.DATA_ZONES: ["ZONE3"],
        yamaha_ynca.const.DATA_MODELNAME: "ModelName",
    }
    assert len(mock_setup.mock_calls) == 1
    assert len(mock_setup_entry.mock_calls) == 1


async def test_network_rejects_invalid_input(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(
        yamaha_ynca.DOMAIN, context={"source": "network"}
    )

    with pytest.raises(InvalidData):
        await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                yamaha_ynca.const.CONF_HOST: "hostname",
                "network_options": {yamaha_ynca.const.CONF_PORT: "not a port"},
            },
        )


async def test_network_connection_failure_retains_port(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(
        yamaha_ynca.DOMAIN, context={"source": "network"}
    )
    with patch(
        "ynca.YncaApi.connection_check",
        side_effect=ynca.YncaConnectionFailed("Connection failed"),
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {"host": "receiver", "network_options": {"port": 12345}},
        )

    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "connection_failed_network"}
    fields = probatio.to_field_list(
        result["data_schema"], custom_serializer=cv.custom_serializer
    )
    assert fields[1]["default"] == {"port": 12345}
    assert result["data_schema"]({}) == {
        "host": "receiver",
        "network_options": {"port": 12345},
    }


@pytest.mark.parametrize(
    "serial_url",
    [
        "/dev/ttyUSB0",
        "esphome-hass://esphome/entry_id?port_name=uart",
        "rfc2217://receiver:1234",
    ],
)
async def test_serial_connect(hass: HomeAssistant, serial_url: str) -> None:
    result = await hass.config_entries.flow.async_init(
        yamaha_ynca.DOMAIN, context={"source": "serial"}
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] is None
    assert result["description_placeholders"] == {
        "serialx_url_handlers_link": "https://puddly.github.io/serialx"
    }

    with (
        patch(
            "ynca.YncaApi.connection_check",
            return_value=ynca.YncaConnectionCheckResult("ModelName", ["ZONE2"]),
        ) as mock_setup,
        patch(
            "custom_components.yamaha_ynca.async_setup_entry",
            return_value=True,
        ) as mock_setup_entry,
    ):
        result2 = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                yamaha_ynca.CONF_SERIAL_URL: serial_url,
            },
        )
        await hass.async_block_till_done()

    assert result2["type"] == FlowResultType.CREATE_ENTRY
    assert result2["title"] == "ModelName"
    assert result2["data"] == {
        yamaha_ynca.const.CONF_SERIAL_URL: serial_url,
        yamaha_ynca.const.DATA_ZONES: ["ZONE2"],
        yamaha_ynca.const.DATA_MODELNAME: "ModelName",
    }
    assert len(mock_setup.mock_calls) == 1
    assert len(mock_setup_entry.mock_calls) == 1


async def test_abort_on_duplicate_entry(hass: HomeAssistant, mock_ynca: Mock) -> None:
    await setup_integration(hass, mock_ynca)

    # Flow goes to menu with connection options
    result = await hass.config_entries.flow.async_init(
        yamaha_ynca.DOMAIN,
        context={"source": config_entries.SOURCE_USER},
    )
    assert result["type"] == FlowResultType.MENU

    # Select serial for this test
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={"next_step_id": "serial"},
    )

    assert result["type"] == FlowResultType.FORM
    assert result["errors"] is None

    result2 = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            yamaha_ynca.const.CONF_SERIAL_URL: "SerialUrl",  # Same as existing entry
        },
    )
    await hass.async_block_till_done()

    # Flow is aborted (as intended)
    assert result2["type"] == FlowResultType.ABORT
    assert result2["reason"] == "already_configured"


async def test_connection_error(hass: HomeAssistant) -> None:
    """Test we handle cannot connect error."""
    result = await hass.config_entries.flow.async_init(
        yamaha_ynca.DOMAIN, context={"source": "serial"}
    )

    with patch(
        "ynca.YncaApi.connection_check",
        side_effect=ynca.YncaConnectionError("Connection error"),
    ):
        result2 = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                yamaha_ynca.CONF_SERIAL_URL: "SerialUrl",
            },
        )

    assert result2["type"] == FlowResultType.FORM
    assert result2["errors"] == {"base": "connection_error"}


async def test_connection_failed(hass: HomeAssistant) -> None:
    """Test we handle cannot connect error."""
    result = await hass.config_entries.flow.async_init(
        yamaha_ynca.DOMAIN, context={"source": "serial"}
    )

    with patch(
        "ynca.YncaApi.connection_check",
        side_effect=ynca.YncaConnectionFailed("Connection failed"),
    ):
        result2 = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                yamaha_ynca.CONF_SERIAL_URL: "SerialUrl",
            },
        )

    assert result2["type"] == FlowResultType.FORM
    assert result2["errors"] == {"base": "connection_failed_serial"}
    assert result2["description_placeholders"] == {
        "serialx_url_handlers_link": "https://puddly.github.io/serialx"
    }


async def test_unhandled_exception(hass: HomeAssistant) -> None:
    """Test we handle random exceptions."""
    result = await hass.config_entries.flow.async_init(
        yamaha_ynca.DOMAIN, context={"source": "serial"}
    )

    with patch(
        "ynca.YncaApi.connection_check",
        side_effect=Exception("Unhandled exception"),
    ):
        result2 = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                yamaha_ynca.CONF_SERIAL_URL: "SerialUrl",
            },
        )

    assert result2["type"] == FlowResultType.FORM
    assert result2["errors"] == {"base": "unknown"}


@pytest.mark.parametrize(
    "serial_url",
    [
        "old_serial_port",
        "esphome-hass://esphome/entry_id?port_name=uart",
        "rfc2217://receiver:1234",
    ],
)
async def test_reconfigure_serial(
    hass: HomeAssistant, mock_ynca: Mock, serial_url: str
) -> None:
    integration = await setup_integration(hass, mock_ynca, serial_url=serial_url)

    # Flow goes to menu with connection options
    result = await hass.config_entries.flow.async_init(
        yamaha_ynca.DOMAIN,
        context={
            "source": config_entries.SOURCE_RECONFIGURE,
            "entry_id": integration.entry.entry_id,
        },
    )
    assert result["type"] == FlowResultType.MENU

    # Select serial for this test
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={"next_step_id": "serial"},
    )

    assert result["type"] == FlowResultType.FORM
    assert result["errors"] is None
    assert result["data_schema"]({}) == {yamaha_ynca.const.CONF_SERIAL_URL: serial_url}

    with (
        patch(
            "ynca.YncaApi.connection_check",
            return_value=ynca.YncaConnectionCheckResult("ModelName", ["ZONE3"]),
        ) as mock_setup,
        patch(
            "custom_components.yamaha_ynca.async_setup_entry",
            return_value=True,
        ) as mock_setup_entry,
    ):
        result2 = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                yamaha_ynca.const.CONF_SERIAL_URL: "new_serial_port",
            },
        )
        await hass.async_block_till_done()

    assert len(mock_setup.mock_calls) == 1
    assert len(mock_setup_entry.mock_calls) == 1

    # Entry got updated and flow is aborted (as intended)
    assert (
        integration.entry.data[yamaha_ynca.const.CONF_SERIAL_URL] == "new_serial_port"
    )
    assert result2["type"] == FlowResultType.ABORT
    assert result2["reason"] == "reconfigure_successful"


@pytest.mark.parametrize("port", [None, 44444])
async def test_reconfigure_network(
    hass: HomeAssistant, mock_ynca: Mock, port: int | None
) -> None:
    integration = await setup_integration(
        hass, mock_ynca, serial_url="socket://old_hostname_or_ipaddress:12345"
    )

    # Flow goes to menu with connection options
    result = await hass.config_entries.flow.async_init(
        yamaha_ynca.DOMAIN,
        context={
            "source": config_entries.SOURCE_RECONFIGURE,
            "entry_id": integration.entry.entry_id,
        },
    )
    assert result["type"] == FlowResultType.MENU

    # Select network for this test
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={"next_step_id": "network"},
    )

    assert result["type"] == FlowResultType.FORM
    assert result["errors"] is None
    fields = probatio.to_field_list(
        result["data_schema"], custom_serializer=cv.custom_serializer
    )
    assert fields[1]["default"] == {"port": 12345}
    assert result["data_schema"]({"host": "hostname"}) == {
        "host": "hostname",
        "network_options": {"port": 12345},
    }
    user_input: dict[str, Any] = {yamaha_ynca.const.CONF_HOST: "hostname_or_ipaddress"}
    if port is not None:
        user_input["network_options"] = {yamaha_ynca.const.CONF_PORT: port}

    with (
        patch(
            "ynca.YncaApi.connection_check",
            return_value=ynca.YncaConnectionCheckResult("ModelName", ["ZONE3"]),
        ) as mock_setup,
        patch(
            "custom_components.yamaha_ynca.async_setup_entry",
            return_value=True,
        ) as mock_setup_entry,
    ):
        result2 = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            user_input,
        )
        await hass.async_block_till_done()

    assert len(mock_setup.mock_calls) == 1
    assert len(mock_setup_entry.mock_calls) == 1

    # Entry got updated and flow is aborted (as intended)
    assert (
        integration.entry.data[yamaha_ynca.const.CONF_SERIAL_URL]
        == f"socket://hostname_or_ipaddress:{port if port is not None else 12345}"
    )
    assert result2["type"] == FlowResultType.ABORT
    assert result2["reason"] == "reconfigure_successful"
