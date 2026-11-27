using System;
using System.Drawing;
using System.Globalization;

internal static class SetupChecks
{
    private const string Phone = "00000000-0102030405060708";
    private const string Other = "00000000-0102030405060709";

    internal static void Main(string[] args)
    {
        Require(SetupWindow.ParseAccount(Output("{\"authenticated\":false}")) == SetupWindow.AppleAccountState.SignIn,
            "Signed-out users must sign in before continuing.");
        Require(SetupWindow.ParseAccount(Output("{\"authenticated\":true,\"has_auth_token\":false}")) == SetupWindow.AppleAccountState.SignIn,
            "A cached account without its signing token must sign in again.");
        Require(SetupWindow.ParseAccount(Output("{\"authenticated\":true}")) == SetupWindow.AppleAccountState.SignIn,
            "An incomplete session can't start setup.");
        Require(SetupWindow.ParseAccount(Output("{\"authenticated\":true,\"has_auth_token\":true}")) == SetupWindow.AppleAccountState.Ready,
            "A confirmed session can proceed to the installation screen.");
        Require(SetupWindow.ParseAccount(Output("{\"authenticated\":true,\"has_auth_token\":true}", 1)) == SetupWindow.AppleAccountState.Unavailable,
            "A failing signing command can't unlock installation.");
        Require(SetupWindow.ParseAccount(Output("malformed")) == SetupWindow.AppleAccountState.Unavailable,
            "An unreadable response can't unlock installation.");
        Console.WriteLine("PASS Apple account gate rejects missing, invalid, and incomplete sessions");

        Require(SetupWindow.InstallFailure(Output("{\"status\":\"error\",\"error\":\"Apple would not issue a signing certificate (7460)\"}", 1)) == "error",
            "Signing errors must not be mistaken for expired sessions.");
        Require(SetupWindow.InstallFailure(Output("{\"status\":\"certificate_limit\"}", 1)) == "certificate_limit",
            "Keep the account active when Apple declines another signing certificate.");
        Require(SetupWindow.InstallFailure(Output("{\"status\":\"reauthentication_required\"}", 1)) == "reauthentication_required",
            "Ask for sign-in when the signing engine explicitly reports it.");

        var onlyPhone = SetupWindow.UsbSerials(Output("[" + Device(Phone, "USB") + "," +
            Device(Phone, "usb") + "," + Device(Other, "Network") + "," + Device("invalid", "USB") + "]"));
        Require(onlyPhone.Count == 1 && onlyPhone.Contains(Phone), "Use only one unique USB device.");
        Require(SetupWindow.UsbSerials(Output("[" + Device(Phone, "Network") + "]")).Count == 0, "Ignore Wi-Fi devices.");
        Require(SetupWindow.UsbSerials(Output("[" + Device(Phone, "USB") + "," + Device(Other, "USB") + "]")).Count == 2,
            "Keep both USB devices visible to the multiple-device guard.");

        const string team = "A1B2C3D4E5";
        const string bundle = "local.canhnoi.monitor." + team;
        Require(SetupWindow.Installed(InstallOutput(0, "installed", bundle, Phone), Phone), "Accept matching engine confirmation.");
        Require(SetupWindow.Installed(InstallOutput(0, "installed", bundle, Phone.Replace("-", "")), Phone),
            "Accept the engine's unhyphenated spelling of the same device.");
        Require(!SetupWindow.Installed(InstallOutput(0, "installed", "local.canhnoi.monitor.OTHERTEAM0", Phone), Phone),
            "Reject a bundle belonging to a different signing team.");
        Require(!SetupWindow.Installed(InstallOutput(0, "installed", bundle, Other), Phone), "Reject a result for another device.");
        Require(!SetupWindow.Installed(InstallOutput(0, "installed", "other.app", Phone), Phone), "Reject a result for another app.");
        Require(!SetupWindow.Installed(InstallOutput(0, "prepared", bundle, Phone), Phone), "Preparation does not mean installed.");
        Require(!SetupWindow.Installed(InstallOutput(1, "installed", bundle, Phone), Phone), "Reject a nonzero engine exit.");
        Require(!SetupWindow.Installed(Output("malformed"), Phone), "Reject a malformed response.");
        var localExpiry = new DateTimeOffset(2026, 11, 25, 9, 0, 0, TimeSpan.Zero).ToLocalTime();
        Require(SetupWindow.FormatExpiry("2026-11-25T09:00:00+00:00").Contains(localExpiry.ToString("dd/MM/yyyy HH:mm", CultureInfo.InvariantCulture)),
            "Read a returned profile expiration in the local time zone.");
        Require(SetupWindow.FormatExpiry("2026-11-25T09:00:00.123456+00:00").Length > 0, "Accept microseconds from the signing engine.");
        Require(SetupWindow.FormatExpiry("") == "" && SetupWindow.FormatExpiry("unknown") == "", "Never guess a profile expiration.");
        Console.WriteLine("PASS USB targeting, installation confirmation and profile expiration");
        if (args.Length == 1) {
            using (new SetupFonts(args[0]))
            using (var regular = SetupFonts.Create(10))
            using (var bold = SetupFonts.Create(12, FontStyle.Bold)) {
                Require(regular.Name == "Allo" && bold.Name == "Allo" && bold.Bold, "Load both packaged Allo styles.");
            }
            Console.WriteLine("PASS packaged Allo Regular and Bold load in Windows");
        }
    }

    private static SetupWindow.CommandResult Output(string json, int code = 0)
    {
        return new SetupWindow.CommandResult { Code = code, Output = json };
    }

    private static SetupWindow.CommandResult InstallOutput(int code, string status, string bundle, string serial)
    {
        return Output("{\"status\":\"" + status + "\",\"bundle_id\":\"" + bundle + "\",\"team_id\":\"A1B2C3D4E5\",\"udid\":\"" + serial + "\"}", code);
    }

    private static string Device(string serial, string connection)
    {
        return "{\"serial\":\"" + serial + "\",\"connection_type\":\"" + connection + "\"}";
    }

    private static void Require(bool condition, string message)
    {
        if (!condition) throw new InvalidOperationException(message);
    }
}
