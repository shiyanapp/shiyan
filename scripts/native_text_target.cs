using System;
using System.Globalization;
using System.IO;
using System.Threading;
using System.Windows.Forms;

internal static class NativeTextTarget
{
    [STAThread]
    private static int Main(string[] args)
    {
        if (args.Length < 3)
        {
            return 2;
        }

        string readyPath = args[0];
        string requestPath = args[1];
        string responsePath = args[2];
        Form form = new Form
        {
            Text = "Shiyan Native Text Target",
            Width = 700,
            Height = 350
        };
        TextBox textBox = new TextBox
        {
            Multiline = true,
            Dock = DockStyle.Fill,
            AcceptsReturn = true,
            Text = "start:end"
        };
        textBox.SelectionStart = 6;
        textBox.SelectionLength = 0;
        form.Controls.Add(textBox);
        form.Show();
        textBox.Focus();
        File.WriteAllText(
            readyPath,
            string.Join(
                " ",
                form.Handle.ToInt64().ToString(CultureInfo.InvariantCulture),
                textBox.Handle.ToInt64().ToString(CultureInfo.InvariantCulture)
            )
        );

        System.Windows.Forms.Timer timer = new System.Windows.Forms.Timer();
        timer.Interval = 25;
        timer.Tick += delegate
        {
            if (File.Exists(requestPath))
            {
                File.WriteAllText(responsePath, textBox.Text);
                form.Close();
            }
        };
        timer.Start();
        Application.Run(form);
        return 0;
    }
}
