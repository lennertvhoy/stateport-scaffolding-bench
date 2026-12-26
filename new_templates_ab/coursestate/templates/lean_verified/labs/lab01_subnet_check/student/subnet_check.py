"""Student starter for Lab 01: IPv4 Subnet Membership and Usable Host Counter.

Complete `is_in_subnet` and `usable_host_count` using Python's `ipaddress` module.
"""

from __future__ import annotations


def is_in_subnet(ip_str: str, cidr_str: str) -> bool:
    """Return True if IPv4 address `ip_str` belongs to IPv4 network `cidr_str`.

    Raise ValueError for invalid IPv4 addresses, invalid CIDR blocks, or IPv6 inputs.
    """
    # TODO: replace starter stub with proper IPv4 validation and membership check.
    return False


def usable_host_count(cidr_str: str) -> int:
    """Return usable host count for an IPv4 CIDR block.

    Rules:
    - /32 -> 1 (single host route)
    - /31 -> 2 (RFC 3021 point-to-point link)
    - /0 .. /30 -> total addresses minus network and broadcast (2**(32-prefix) - 2)
    Raise ValueError for invalid CIDR or IPv6 input.
    """
    # TODO: replace starter stub with CIDR host count calculation.
    return 0
