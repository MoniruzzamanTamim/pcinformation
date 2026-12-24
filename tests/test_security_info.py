import unittest

from collectors.security_info import FirewallProfile, WindowsSecurityStatus


class WindowsSecurityStatusTests(unittest.TestCase):
    def test_reports_disabled_firewall_as_attention(self) -> None:
        status = WindowsSecurityStatus(
            defender_enabled=True,
            real_time_protection_enabled=True,
            antivirus_inventory_available=True,
            registered_antivirus=(),
            firewall_profiles=(
                FirewallProfile("Domain", True),
                FirewallProfile("Private", False),
                FirewallProfile("Public", True),
            ),
            secure_boot_enabled=True,
        )
        self.assertTrue(status.assessment.startswith("Attention:"))

    def test_incomplete_checks_are_not_reported_as_safe(self) -> None:
        status = WindowsSecurityStatus(
            defender_enabled=None,
            real_time_protection_enabled=None,
            antivirus_inventory_available=False,
            registered_antivirus=(),
            firewall_profiles=(),
            secure_boot_enabled=None,
        )
        self.assertTrue(status.assessment.startswith("Incomplete:"))

    def test_all_enabled_checks_report_only_checked_items(self) -> None:
        status = WindowsSecurityStatus(
            defender_enabled=True,
            real_time_protection_enabled=True,
            antivirus_inventory_available=True,
            registered_antivirus=(),
            firewall_profiles=(
                FirewallProfile("Domain", True),
                FirewallProfile("Private", True),
                FirewallProfile("Public", True),
            ),
            secure_boot_enabled=True,
        )
        self.assertEqual(status.assessment, "No issues found in the checked items.")


if __name__ == "__main__":
    unittest.main()
