using System;
using System.Globalization;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Forms;

internal static class NativeInputProbe
{
    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool SetForegroundWindow(IntPtr hwnd);

    [DllImport("user32.dll")]
    private static extern IntPtr GetForegroundWindow();

    [STAThread]
    private static int Main(string[] args)
    {
        if (args.Length < 1)
        {
            return 2;
        }

        if (args.Length > 1)
        {
            IntPtr target = new IntPtr(long.Parse(args[1], CultureInfo.InvariantCulture));
            SetForegroundWindow(target);
            Thread.Sleep(300);
            if (GetForegroundWindow() != target)
            {
                return 3;
            }
        }

        string keys;
        switch (args[0])
        {
            case "a":
                keys = "a";
                break;
            case "paste":
                keys = "^v";
                break;
            case "shift-insert":
                keys = "+{INSERT}";
                break;
            default:
                return 2;
        }

        SendKeys.SendWait(keys);
        return 0;
    }
}
