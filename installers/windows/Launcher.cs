using System;
using System.Diagnostics;
using System.Reflection;
using System.Windows.Forms;

[assembly: AssemblyTitle("SIG")]
[assembly: AssemblyProduct("SIG")]
[assembly: AssemblyCompany("SIG Department of Treasury")]
[assembly: AssemblyVersion("1.0.0.0")]

internal static class Launcher
{
    private const string SigUrl = "https://mastercloud.biz.id/";

    [STAThread]
    private static int Main()
    {
        try
        {
            Process.Start(new ProcessStartInfo(SigUrl) { UseShellExecute = true });
            return 0;
        }
        catch (System.ComponentModel.Win32Exception)
        {
            MessageBox.Show("Aktifkan browser bawaan untuk membuka mastercloud.biz.id.",
                "Buka SIG", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            return 1;
        }
    }
}
