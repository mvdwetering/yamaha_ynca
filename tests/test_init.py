"""Test the Yamaha (YNCA) config flow."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import Mock, create_autospec, patch

from homeassistant.config_entries import ConfigEntryState
from homeassistant.exceptions import ConfigEntryNotReady
from pytest_homeassistant.common import MockConfigEntry

from custom_components import yamaha_ynca
from tests.mock_yncaconnection import YncaConnectionMock
import ynca

from .conftest import setup_integration

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers import device_registry as dr


async def test_async_setup_entry(  # noqa: PLR0913
    hass: HomeAssistant,
    device_reg: dr.DeviceRegistry,
    mock_ynca: Mock,
    mock_zone_main_with_zoneb: Mock,
    mock_zone_zone2: Mock,
    mock_zone_zone3: Mock,
    mock_zone_zone4: Mock,
) -> None:
    """Test a successful setup entry."""
    mock_ynca.main = mock_zone_main_with_zoneb
    mock_ynca.zone2 = mock_zone_zone2
    mock_ynca.zone3 = mock_zone_zone3
    mock_ynca.zone4 = mock_zone_zone4

    integration = await setup_integration(hass, mock_ynca)

    assert len(hass.config_entries.async_entries(yamaha_ynca.DOMAIN)) == 1
    assert integration.entry.state is ConfigEntryState.LOADED

    assert len(mock_ynca.initialize.mock_calls) == 1
    assert mock_ynca is integration.entry.runtime_data.api

    assert len(device_reg.devices) == 5

    for zone_id in ["MAIN", "ZONE2", "ZONE3", "ZONE4"]:
        device = device_reg.async_get_device_by_identifier(
            (yamaha_ynca.DOMAIN, f"{integration.entry.entry_id}_{zone_id}"),
            integration.entry.entry_id,
        )
        assert device is not None
        assert device.manufacturer == "Yamaha"
        assert device.model == "ModelName"
        assert device.sw_version == "1.0/2.3"
        assert device.name == f"ModelName {zone_id}"
        assert device.configuration_url is None

    device = device_reg.async_get_device_by_identifier(
        (yamaha_ynca.DOMAIN, f"{integration.entry.entry_id}_ZONEB"),
        integration.entry.entry_id,
    )

    assert device is not None
    assert device.manufacturer == "Yamaha"
    assert device.model == "ModelName"
    assert device.sw_version == "1.0/2.3"
    assert device.name == "ModelName ZoneB"
    assert device.configuration_url is None


async def test_async_setup_entry_socket_has_configuration_url(
    hass: HomeAssistant,
    device_reg: dr.DeviceRegistry,
    mock_ynca: Mock,
    mock_zone_main: Mock,
) -> None:
    """Test a successful setup entry."""
    mock_ynca.main = mock_zone_main

    integration = await setup_integration(
        hass, mock_ynca, serial_url="socket://1.2.3.4:4321"
    )

    device = device_reg.async_get_device_by_identifier(
        (yamaha_ynca.DOMAIN, f"{integration.entry.entry_id}_MAIN"),
        integration.entry.entry_id,
    )
    assert device is not None
    assert device.configuration_url == "http://1.2.3.4"


async def test_async_setup_entry_audio_input_workaround_applied(
    hass: HomeAssistant, mock_ynca: Mock, mock_zone_main: Mock
) -> None:
    """Test a successful setup entry."""
    mock_ynca.main = mock_zone_main
    mock_ynca.sys.modelname = "RX-V475"

    await setup_integration(hass, mock_ynca)

    assert mock_ynca.sys.inpnameaudio == "AUDIO"


async def test_async_setup_entry_audio_input_workaround_not_applied(
    hass: HomeAssistant, mock_ynca: Mock, mock_zone_main: Mock
) -> None:
    """Test a successful setup entry."""
    mock_ynca.main = mock_zone_main
    mock_ynca.sys.modelname = "RX-A6A"

    await setup_integration(hass, mock_ynca)

    assert getattr(mock_ynca.sys, "inpnameaudio", None) is None


async def test_async_setup_entry_preset_removed(
    hass: HomeAssistant, mock_ynca: Mock, mock_zone_main: Mock
) -> None:
    """Test a successful setup entry."""
    mock_ynca.main = mock_zone_main
    mock_ynca.netradio = create_autospec(ynca.NetRadio)
    mock_ynca.netradio.id = ynca.NetRadio.id

    connection_mock = YncaConnectionMock()
    connection_mock.setup_responses(
        [
            (
                ("NETRADIO", "PRESET"),
                [
                    ("@RESTRICTED", "", ""),
                ],
            ),
            (
                ("NETRADIO", "AVAIL"),
                [
                    ("NETRADIO", "AVAIL", "Ready"),
                ],
            ),
        ]
    )

    mock_ynca.get_raw_connection.return_value = connection_mock

    await setup_integration(hass, mock_ynca)

    assert hasattr(mock_ynca.netradio, "preset") is False


async def test_async_setup_entry_preset_not_removed(
    hass: HomeAssistant, mock_ynca: Mock, mock_zone_main: Mock
) -> None:
    """Test a successful setup entry."""
    mock_ynca.main = mock_zone_main
    mock_ynca.netradio = create_autospec(ynca.NetRadio)
    mock_ynca.netradio.id = ynca.NetRadio.id
    mock_ynca.get_attr = Mock(
        side_effect=lambda name, default=None: (
            mock_ynca.netradio if name == "netradio" else default
        )
    )

    connection_mock = YncaConnectionMock()
    connection_mock.setup_responses(
        [
            (
                ("NETRADIO", "AVAIL"),
                [
                    ("NETRADIO", "AVAIL", "Ready"),
                ],
            ),
        ]
    )

    mock_ynca.get_raw_connection.return_value = connection_mock

    await setup_integration(hass, mock_ynca)

    assert hasattr(mock_ynca.netradio, "preset") is True


async def test_async_setup_entry_fails_with_connection_error(
    hass: HomeAssistant, mock_ynca: Mock
) -> None:
    """Test a successful setup entry."""
    integration = await setup_integration(hass, mock_ynca, skip_setup=True)

    mock_ynca.initialize.side_effect = ynca.YncaConnectionError("Connection error")

    with patch("ynca.YncaApi", return_value=mock_ynca):
        await hass.config_entries.async_setup(integration.entry.entry_id)
        await hass.async_block_till_done()

    assert integration.entry.state is ConfigEntryState.SETUP_RETRY

    # Unload to avoid errors about "Lingering timer" which was started to retry setup
    await hass.config_entries.async_unload(integration.entry.entry_id)


async def test_async_setup_entry_fails_with_connection_failed(
    hass: HomeAssistant, mock_ynca: Mock
) -> None:
    """Test a successful setup entry."""
    integration = await setup_integration(hass, mock_ynca, skip_setup=True)

    mock_ynca.initialize.side_effect = ynca.YncaConnectionFailed("Connection failed")

    with patch("ynca.YncaApi", return_value=mock_ynca):
        await hass.config_entries.async_setup(integration.entry.entry_id)
        await hass.async_block_till_done()

    assert integration.entry.state is ConfigEntryState.SETUP_RETRY

    # Unload to avoid errors about "Lingering timer" which was started to retry setup
    await hass.config_entries.async_unload(integration.entry.entry_id)


async def test_async_setup_entry_fails_with_initialization_failed_error(
    hass: HomeAssistant, mock_ynca: Mock
) -> None:
    """Test a successful setup entry."""
    integration = await setup_integration(hass, mock_ynca, skip_setup=True)

    mock_ynca.initialize.side_effect = ynca.YncaInitializationFailedException(
        "Initialize failed"
    )

    with patch("ynca.YncaApi", return_value=mock_ynca):
        await hass.config_entries.async_setup(integration.entry.entry_id)
        await hass.async_block_till_done()

    assert integration.entry.state is ConfigEntryState.SETUP_RETRY

    # Unload to avoid errors about "Lingering timer" which was started to retry setup
    await hass.config_entries.async_unload(integration.entry.entry_id)


async def test_async_setup_entry_fails_with_config_entry_not_ready(
    hass: HomeAssistant, mock_ynca: Mock
) -> None:
    """Test setup retries when ConfigEntryNotReady is raised during initialization."""
    integration = await setup_integration(hass, mock_ynca, skip_setup=True)

    mock_ynca.initialize.side_effect = ConfigEntryNotReady("ESPHome has not loaded yet")

    with patch("ynca.YncaApi", return_value=mock_ynca):
        await hass.config_entries.async_setup(integration.entry.entry_id)
        await hass.async_block_till_done()

    assert integration.entry.state is ConfigEntryState.SETUP_RETRY

    # Unload to avoid errors about "Lingering timer" which was started to retry setup
    await hass.config_entries.async_unload(integration.entry.entry_id)


async def test_async_setup_entry_fails_unknown_reason(
    hass: HomeAssistant, mock_ynca: Mock
) -> None:
    """Test a successful setup entry."""
    integration = await setup_integration(hass, mock_ynca, skip_setup=True)

    mock_ynca.initialize.side_effect = Exception("Unexpected exception")

    with patch("ynca.YncaApi", return_value=mock_ynca):
        await hass.config_entries.async_setup(integration.entry.entry_id)
        await hass.async_block_till_done()

    assert integration.entry.state is ConfigEntryState.SETUP_ERROR


async def test_async_unload_entry(
    hass: HomeAssistant, mock_ynca: Mock, mock_zone_main: Mock
) -> None:
    """Test successful unload of entry."""
    mock_ynca.main = mock_zone_main
    integration = await setup_integration(hass, mock_ynca)

    assert await hass.config_entries.async_unload(integration.entry.entry_id)
    await hass.async_block_till_done()

    mock_ynca.close.assert_called_once()
    assert integration.entry.state is ConfigEntryState.NOT_LOADED


@patch("homeassistant.config_entries.ConfigEntries.async_reload")
async def test_reload_on_disconnect(
    async_reload_mock: Mock, hass: HomeAssistant, mock_ynca: Mock, mock_zone_main: Mock
) -> None:
    """Test successful unload of entry."""
    mock_ynca.main = mock_zone_main
    integration = await setup_integration(hass, mock_ynca)

    # on_disconnect gets called from a normal thread
    # also do that in the test otherwise it will hang
    await hass.async_add_executor_job(integration.on_disconnect)
    await hass.async_block_till_done()

    assert len(async_reload_mock.mock_calls) == 1
    assert async_reload_mock.call_args.args[0] == integration.entry.entry_id


async def test_update_configentry(
    hass: HomeAssistant, mock_ynca: Mock, mock_zone_main: Mock, mock_zone_zone3: Mock
) -> None:
    """Test successful unload of entry."""
    mock_ynca.main = mock_zone_main
    mock_ynca.zone3 = mock_zone_zone3

    entry = MockConfigEntry(
        version=7,
        domain=yamaha_ynca.DOMAIN,
        entry_id="entry_id",
        title="MODELNAME",
        data={
            yamaha_ynca.CONF_SERIAL_URL: "serial_url",
            yamaha_ynca.const.DATA_MODELNAME: "modelname",
            # no zones, will be added by function under test: yamaha_ynca.const.DATA_ZONES: zones,
        },
    )
    entry.add_to_hass(hass)

    await yamaha_ynca.update_configentry(hass, entry, mock_ynca)

    assert "zones" in entry.data
    assert "MAIN" in entry.data["zones"]
    assert "ZONE2" not in entry.data["zones"]
    assert "ZONE3" in entry.data["zones"]
    assert "ZONE4" not in entry.data["zones"]
