"""Parser for Inkbird BLE advertisements."""

from __future__ import annotations

from sensor_state_data import (
    DeviceClass,
    DeviceKey,
    SensorDescription,
    SensorDeviceInfo,
    SensorUpdate,
    SensorValue,
    Units,
)

from .parser import (
    IAM_T1_MAX_CO2_CALIBRATION,
    IAM_T1_SAMPLING_INTERVALS,
    INKBIRDBluetoothDeviceData,
    Model,
)

__version__ = "1.7.1"

__all__ = [
    "IAM_T1_MAX_CO2_CALIBRATION",
    "IAM_T1_SAMPLING_INTERVALS",
    "DeviceClass",
    "DeviceKey",
    "INKBIRDBluetoothDeviceData",
    "Model",
    "SensorDescription",
    "SensorDeviceInfo",
    "SensorUpdate",
    "SensorValue",
    "Units",
]
