using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Text;
using System.Globalization;
using System.IO;
using System.Net;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Runtime.Versioning;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;

[assembly: TargetFramework(".NETFramework,Version=v4.8")]
[assembly: AssemblyTitle("KoBi Setup")]
[assembly: AssemblyProduct("KoBi")]
[assembly: AssemblyCompany("Neko Core")]

internal static class Program
{
    [STAThread]
    private static void Main()
    {
        bool firstInstance;
        using (var instance = new Mutex(true, @"Local\NekoCore.KoBi.Setup", out firstInstance)) {
            if (!firstInstance) return;
            Run();
        }
    }

    private static void Run()
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        using (new SetupFonts(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "tools", "windows", "fonts")))
            Application.Run(new SetupWindow());
    }
}

internal sealed class SetupWindow : Form
{
    private static readonly Color White = Color.White;
    private static readonly Color Canvas = Color.FromArgb(241, 247, 255);
    private static readonly Color Ink = Color.FromArgb(23, 36, 56);
    private static readonly Color Muted = Color.FromArgb(59, 76, 100);
    private static readonly Color Line = Color.FromArgb(215, 226, 242);
    private static readonly Color Accent = Color.FromArgb(8, 98, 218);
    private static readonly Color AccentHover = Color.FromArgb(7, 80, 181);
    private static readonly Color Success = Color.FromArgb(26, 103, 72);
    private static readonly Color Error = Color.FromArgb(140, 57, 39);
    private const string VideoUrl = "http://127.0.0.1:8789/";
    private const string Bundle = "local.canhnoi.monitor";
    private const string InstallAction = "Cài KoBi";
    private const string ConnectAction = "Cắm cáp và mở khóa iPhone";
    private readonly string root = AppDomain.CurrentDomain.BaseDirectory;
    private readonly string signerPath = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "runtime", "signer", "python", "python.exe");
    private readonly Label setupTitle = LabelText("Apple ID", 23, Ink, FontStyle.Bold);
    private readonly Label deviceStatus = Value("Đang kiểm tra đăng nhập…");
    private readonly Label installStatus = Value("");
    private readonly Label ipaStatus = Value("Đang kiểm tra gói đi kèm…");
    private readonly Label videoStatus = Value("Phân tích video trên PC.");
    private readonly Label lanStatus = Value("Wi-Fi tại nhà");
    private readonly Label next = Value("");
    private readonly Button install = ButtonText(InstallAction, true);
    private readonly Button chooseIpa = ButtonText("Chọn IPA khác", false);
    private readonly Button copyIpa = ButtonText("Chép đường dẫn", false);
    private readonly Button videoStart = ButtonText("Chọn video trên PC", false);
    private readonly Button videoStop = ButtonText("Dừng máy chủ video", false);
    private readonly Button lanPrepare = ButtonText("Tạo hồ sơ Wi-Fi", false);
    private readonly Button lanOpen = ButtonText("Mở thư mục", false);
    private readonly LinkLabel signOut = ActionLink("Đăng xuất Apple ID");
    private readonly System.Windows.Forms.Timer usbRefresh = new System.Windows.Forms.Timer { Interval = 450 };
    private readonly Label[] progressLabels = new Label[5];
    private readonly Control progressSurface;
    private readonly RowStyle progressRow;
    private InstallStep activeStep;
    private AppleAccountState accountState;
    private bool checkingAccount;
    private bool signingIn;
    private bool needsReauthentication;
    private bool? usbConnected;
    private string selectedIpa;
    private string profile;
    private Process videoProcess;
    private bool checkingUsb;
    private bool checkingPackage;
    private bool installing;
    private bool isClosing;

    internal enum AppleAccountState { Checking, SignIn, Ready, Unavailable }
    private enum InstallStep { Account, Package, Phone, Sign, Transfer, Done }

    public SetupWindow()
    {
        SuspendLayout();
        Text = "KoBi Setup";
        StartPosition = FormStartPosition.CenterScreen;
        Size = new Size(820, 680);
        MinimumSize = new Size(620, 460);
        Font = SetupFonts.Create(10);
        Icon = System.Drawing.Icon.ExtractAssociatedIcon(Assembly.GetExecutingAssembly().Location);
        BackColor = Canvas;

        var scroll = new Panel { Dock = DockStyle.Fill, AutoScroll = true, BackColor = Canvas };
        Controls.Add(scroll);
        var body = Stack(Canvas, Padding.Empty);
        body.AutoSize = true;
        body.AutoSizeMode = AutoSizeMode.GrowAndShrink;
        body.Dock = DockStyle.Top;
        scroll.Controls.Add(body);

        var help = ActionLink("Hướng dẫn");
        help.LinkClicked += delegate { OpenTarget(Path.Combine(root, "docs", "windows-quickstart.html")); };
        var mast = SingleRow(2);
        mast.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
        mast.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, 112));
        mast.Controls.Add(BrandHeader(), 0, 0);
        help.TextAlign = ContentAlignment.MiddleRight;
        mast.Controls.Add(help, 1, 0);
        AddRow(body, mast, 48);
        AddRow(body, Gap(), 16);

        var hero = Stack(White, new Padding(24, 20, 24, 12));
        AddRow(hero, setupTitle, 48);
        AddRow(hero, deviceStatus, 32);
        AddRow(hero, Gap(), 12);
        AddRow(hero, Actions(install), 48);
        AddRow(hero, installStatus, 0);
        var heroSurface = Surface(hero);
        AddRow(body, heroSurface, 174);
        var heroRow = body.RowStyles[body.RowCount - 1];
        Action resizeHero = delegate {
            var hasMessage = installStatus.Text.Length != 0;
            hero.RowStyles[hero.RowCount - 1].Height = Px(hasMessage ? 48 : 0);
            heroRow.Height = Px(hasMessage ? 222 : 174);
            installStatus.Visible = hasMessage;
        };
        installStatus.TextChanged += delegate { resizeHero(); };
        DpiChanged += delegate { BeginInvoke(resizeHero); };
        installStatus.Visible = false;
        AddRow(body, Gap(), 12);

        var progressPanel = Stack(White, new Padding(24, 12, 24, 12));
        AddRow(progressPanel, LabelText("Tiến trình cài đặt", 11, Ink, FontStyle.Bold), 28);
        var steps = new[] { "Apple ID", "Gói cài", "Kết nối iPhone", "Ký ứng dụng", "Cài lên iPhone" };
        for (var index = 0; index < steps.Length; index++) {
            var step = SingleRow(2);
            step.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
            step.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, 155));
            step.Controls.Add(LabelText(steps[index], 9.5f, Ink), 0, 0);
            progressLabels[index] = LabelText("", 9.5f, Muted);
            progressLabels[index].TextAlign = ContentAlignment.MiddleRight;
            step.Controls.Add(progressLabels[index], 1, 0);
            AddRow(progressPanel, step, 24);
        }
        progressSurface = Surface(progressPanel);
        progressSurface.Visible = false;
        AddRow(body, progressSurface, 0);
        progressRow = body.RowStyles[body.RowCount - 1];

        var more = ActionLink("Tùy chọn khác");
        var video = ActionLink("Phân tích video");
        video.LinkClicked += async delegate { await OpenVideo(); };
        var quickLinks = SingleRow(2);
        quickLinks.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 55));
        quickLinks.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 45));
        video.TextAlign = ContentAlignment.MiddleRight;
        quickLinks.Controls.Add(more, 0, 0);
        quickLinks.Controls.Add(video, 1, 0);
        AddRow(body, quickLinks, 36);
        AddRow(body, next, 0);
        var noticeRow = body.RowStyles[body.RowCount - 1];
        next.Visible = false;
        next.TextChanged += delegate {
            next.Visible = next.Text.Length != 0;
            noticeRow.Height = Px(next.Visible ? 38 : 0);
        };

        var options = Stack(White, new Padding(24, 12, 24, 12));
        AddRow(options, ipaStatus, 40);
        AddRow(options, Actions(chooseIpa, copyIpa), 42);
        AddRow(options, videoStatus, 42);
        AddRow(options, Actions(videoStart, videoStop), 42);
        AddRow(options, lanStatus, 54);
        AddRow(options, Actions(lanPrepare, lanOpen), 42);
        AddRow(options, signOut, 34);
        var optionsRow = body.RowCount;
        var optionsSurface = Surface(options);
        AddRow(body, optionsSurface, 0);
        optionsSurface.Visible = false;
        more.LinkClicked += delegate {
            var opening = !optionsSurface.Visible;
            body.RowStyles[optionsRow].Height = Px(opening ? 328 : 0);
            optionsSurface.Visible = opening;
            more.Text = opening ? "Ẩn tùy chọn" : "Tùy chọn khác";
            if (opening) scroll.ScrollControlIntoView(optionsSurface);
        };

        AcceptButton = install;
        UpdatePrimaryAction();
        copyIpa.Enabled = videoStop.Enabled = lanOpen.Enabled = false;
        install.Click += async delegate { await ContinueSetup(); };
        chooseIpa.Click += async delegate {
            using (var dialog = new OpenFileDialog { Filter = "Tệp ứng dụng iOS (*.ipa)|*.ipa", CheckFileExists = true })
                if (dialog.ShowDialog(this) == DialogResult.OK) await CheckIpa(dialog.FileName);
        };
        copyIpa.Click += delegate {
            if (selectedIpa == null) return;
            try {
                Clipboard.SetText(selectedIpa);
                next.Text = "Đã chép đường dẫn IPA";
            } catch (ExternalException) {
                next.Text = "Chưa chép được đường dẫn";
            }
        };
        videoStart.Click += async delegate { await OpenVideo(); };
        videoStop.Click += delegate {
            StopVideo();
            videoStatus.ForeColor = Muted;
            videoStatus.Text = "Đã dừng máy chủ video.";
            next.Text = "";
        };
        lanPrepare.Click += async delegate { await PrepareLan(); };
        lanOpen.Click += delegate {
            if (profile != null) OpenTarget(Path.GetDirectoryName(profile));
        };
        signOut.LinkClicked += async delegate { await SignOut(); };
        usbRefresh.Tick += async delegate {
            usbRefresh.Stop();
            await CheckUsb();
        };
        Shown += async delegate {
            scroll.ClientSizeChanged += delegate { FitContent(scroll); };
            scroll.DpiChangedAfterParent += delegate { FitContent(scroll); };
            FitContent(scroll);
            var packaged = Path.Combine(root, "ios-package", "KoBi.ipa");
            await Task.WhenAll(CheckIpa(File.Exists(packaged) ? packaged : null), CheckUsb(), RefreshAccount());
        };
        Activated += async delegate {
            ScheduleUsbCheck();
            await RefreshAccount();
        };
        FormClosing += delegate(object sender, FormClosingEventArgs args) {
            if (installing && args.CloseReason == CloseReason.UserClosing) {
                args.Cancel = true;
                installStatus.Text = "Chờ cài xong để đóng Setup";
            }
        };
        AutoScaleDimensions = new SizeF(96, 96);
        AutoScaleMode = AutoScaleMode.Dpi;
        ResumeLayout(true);
    }

    private int Px(int logical)
    {
        return (logical * DeviceDpi + 48) / 96;
    }

    private void FitContent(Panel scroll)
    {
        var inset = Math.Max(Px(20), (scroll.ClientSize.Width - Px(720)) / 2);
        var padding = new Padding(inset, Px(20), inset, Px(24));
        if (scroll.Padding != padding) scroll.Padding = padding;
    }

    protected override void WndProc(ref Message message)
    {
        base.WndProc(ref message);
        const int DeviceChange = 0x0219;
        const int DeviceNodesChanged = 0x0007;
        if (message.Msg == DeviceChange && message.WParam.ToInt64() == DeviceNodesChanged)
            ScheduleUsbCheck();
    }

    private void ScheduleUsbCheck()
    {
        if (usbRefresh == null || isClosing) return;
        usbRefresh.Stop();
        usbRefresh.Start();
    }

    protected override void OnFormClosed(FormClosedEventArgs e)
    {
        isClosing = true;
        usbRefresh.Dispose();
        StopVideo();
        base.OnFormClosed(e);
    }

    private async Task CheckIpa(string path)
    {
        checkingPackage = true;
        chooseIpa.Enabled = copyIpa.Enabled = false;
        if (!installing) UpdatePrimaryAction();
        ipaStatus.Text = "Đang kiểm tra IPA…";
        try {
            if (path == null) {
                ipaStatus.Text = "Chọn IPA của KoBi";
                return;
            }
            var metadata = await VerifyIpa(path);
            selectedIpa = path;
            ipaStatus.Text = "KoBi " + Read(metadata, "version") + " (" + Read(metadata, "build") + ")";
            installStatus.Text = "";
            HideProgress();
            copyIpa.Enabled = true;
        } catch (Exception) {
            ipaStatus.Text = selectedIpa == null
                ? "IPA không hợp lệ. Chọn lại tệp KoBi."
                : "IPA mới không hợp lệ. Đang dùng tệp trước.";
        } finally {
            checkingPackage = false;
            chooseIpa.Enabled = !installing;
            copyIpa.Enabled = selectedIpa != null;
            if (!installing) UpdatePrimaryAction();
        }
    }

    private async Task<Dictionary<string, object>> VerifyIpa(string path)
    {
        var result = await RunScript("Test-CanhNoiIpa.ps1", "-Ipa", path, "-Json");
        if (Read(result, "state") != "ready_for_signing") throw new InvalidOperationException();
        return result;
    }

    private async Task CheckUsb()
    {
        if (checkingUsb || installing) return;
        checkingUsb = true;
        try {
            var found = await UsbPresent();
            if (installing || isClosing) return;
            usbConnected = found;
            if (accountState == AppleAccountState.Ready) UpdatePrimaryAction();
        } finally {
            checkingUsb = false;
        }
    }

    private async Task<bool> UsbPresent()
    {
        try {
            var exe = Path.Combine(Environment.SystemDirectory, "pnputil.exe");
            var result = await RunHidden(exe, "/enum-devices", "/connected");
            return result.Code == 0 && Regex.IsMatch(result.Output,
                @"USB\\VID_05AC&PID_(?:12|13)[0-9A-F]{2}|^\s*[^:\r\n]+:\s*(Apple iPhone|Apple iPad|Apple Mobile Device USB Composite Device)\s*$",
                RegexOptions.IgnoreCase | RegexOptions.Multiline);
        } catch (Exception) {
            return false;
        }
    }

    private async Task ContinueSetup()
    {
        if (checkingAccount || signingIn || installing || isClosing) return;

        var chosenAction = accountState;
        if (chosenAction == AppleAccountState.SignIn) {
            await OpenAppleSignIn();
            return;
        }
        await RefreshAccount();
        if (!isClosing && chosenAction == AppleAccountState.Ready && accountState == AppleAccountState.Ready)
            await Install();
    }

    private async Task OpenAppleSignIn()
    {
        signingIn = true;
        try {
            using (var dialog = AppleSignInDialog()) {
                if (dialog.ShowDialog(this) == DialogResult.OK)
                    needsReauthentication = false;
                else
                    await RunSigner(5000, null, "cancel-authentication");
            }
        } catch (Exception) {
            ShowInstallStatus("Chưa mở được đăng nhập. Thử lại.", Error);
        } finally {
            signingIn = false;
        }
        await RefreshAccount();
    }

    private async Task SignOut()
    {
        if (checkingAccount || signingIn || installing || isClosing) return;
        signingIn = true;
        UpdatePrimaryAction();
        try {
            var result = await RunSigner(15000, null, "login", "--logout", "--json");
            if (result.Code != 0) throw new InvalidOperationException();
            needsReauthentication = false;
        } catch (Exception) {
            ShowInstallStatus("Chưa đăng xuất được. Thử lại.", Error);
        } finally {
            signingIn = false;
        }
        await RefreshAccount();
    }

    private Form AppleSignInDialog()
    {
        var dialog = new Form {
            Text = "KoBi · Apple ID", Icon = Icon, StartPosition = FormStartPosition.CenterParent,
            ClientSize = new Size(430, 318), BackColor = White, Font = SetupFonts.Create(11),
            AutoScaleDimensions = new SizeF(96, 96), AutoScaleMode = AutoScaleMode.Dpi,
            FormBorderStyle = FormBorderStyle.FixedDialog, MaximizeBox = false, MinimizeBox = false,
            ShowInTaskbar = false, KeyPreview = true
        };
        var layout = Stack(White, new Padding(24));
        dialog.Controls.Add(layout);
        var heading = LabelText("Đăng nhập Apple ID", 21, Ink, FontStyle.Bold);
        AddRow(layout, heading, 42);
        var userLabel = Value("Email hoặc số điện thoại");
        var email = AppleField(userLabel.Text, 254);
        var passwordLabel = Value("Mật khẩu");
        var password = AppleField(passwordLabel.Text, 1024);
        password.UseSystemPasswordChar = true;
        var status = Value("");
        var submit = ButtonText("Đăng nhập", true);
        submit.Enabled = false;
        var cancel = ActionLink("Hủy");
        AddRow(layout, userLabel, 26);
        AddRow(layout, email, 35);
        AddRow(layout, passwordLabel, 26);
        AddRow(layout, password, 35);
        AddRow(layout, status, 48);
        var buttons = Actions(submit);
        cancel.Dock = DockStyle.None;
        cancel.Size = new Size(70, 42);
        cancel.TextAlign = ContentAlignment.MiddleCenter;
        buttons.Controls.Add(cancel);
        AddRow(layout, buttons, 44);
        dialog.AcceptButton = submit;

        var waitingForCode = false;
        var busy = false;
        var secret = "";
        EventHandler update = delegate {
            submit.Enabled = !busy && (waitingForCode ? Regex.IsMatch(email.Text, @"\A[0-9]{6}\z") :
                !String.IsNullOrWhiteSpace(email.Text) && password.Text.Length > 0);
        };
        email.TextChanged += update;
        password.TextChanged += update;
        cancel.LinkClicked += delegate { dialog.Close(); };
        dialog.KeyDown += delegate(object sender, KeyEventArgs args) {
            if (args.KeyCode == Keys.Escape) dialog.Close();
        };
        dialog.FormClosing += delegate(object sender, FormClosingEventArgs args) { args.Cancel = busy; };
        dialog.FormClosed += delegate { secret = ""; password.Clear(); email.Clear(); };
        dialog.Shown += delegate { email.Focus(); };
        var account = "";
        submit.Click += async delegate {
            busy = true;
            update(null, EventArgs.Empty);
            email.Enabled = password.Enabled = cancel.Enabled = false;
            status.ForeColor = Muted;
            status.Text = waitingForCode ? "Đang xác minh…" : "Đang đăng nhập…";
            if (!waitingForCode) {
                account = email.Text.Trim();
                secret = password.Text;
            }
            var response = await Authenticate(account, secret, waitingForCode ? email.Text : "");
            busy = false;
            email.Enabled = password.Enabled = cancel.Enabled = true;
            if (response == "signed_in") {
                dialog.DialogResult = DialogResult.OK;
                return;
            }
            if (response == "code_required") {
                waitingForCode = true;
                heading.Text = "Xác minh Apple ID";
                userLabel.Text = email.AccessibleName = "Mã xác minh";
                email.MaxLength = 6;
                email.Clear();
                password.Clear();
                password.Visible = passwordLabel.Visible = false;
                layout.RowStyles[3].Height = layout.RowStyles[4].Height = 0;
                status.Text = "Nhập mã 6 số Apple gửi.";
                submit.Text = "Xác minh";
            } else {
                if (!waitingForCode) secret = "";
                status.ForeColor = Error;
                status.Text = waitingForCode ? "Chưa xác minh được. Kiểm tra mã hoặc đăng nhập lại." : "Chưa đăng nhập được. Kiểm tra tài khoản và kết nối.";
            }
            update(null, EventArgs.Empty);
            if (waitingForCode) {
                email.SelectAll();
                email.Focus();
            } else {
                password.SelectAll();
                password.Focus();
            }
        };
        return dialog;
    }

    private static TextBox AppleField(string name, int maximumLength)
    {
        return new TextBox {
            AccessibleName = name, Dock = DockStyle.Fill, MaxLength = maximumLength,
            Font = SetupFonts.Create(12), ForeColor = Ink, BorderStyle = BorderStyle.FixedSingle
        };
    }

    private async Task<string> Authenticate(string email, string password, string code)
    {
        try {
            var request = new JavaScriptSerializer().Serialize(new { email, password, code });
            var result = await RunSigner(90000, null, new[] { "authenticate" }, request);
            if (result.Code == 0) return Read(ParseObject(result.Output), "status");
        } catch (Exception) { }
        return "failed";
    }

    private async Task RefreshAccount()
    {
        if (checkingAccount || signingIn || installing || isClosing) return;
        checkingAccount = true;
        UpdatePrimaryAction();
        var previous = accountState;
        try {
            accountState = needsReauthentication ? AppleAccountState.SignIn :
                ParseAccount(await RunSigner(15000, null, "login", "--status", "--json"));
        } catch (Exception) {
            accountState = AppleAccountState.Unavailable;
        } finally {
            checkingAccount = false;
            if (!isClosing) {
                if (previous != accountState) {
                    installStatus.Text = "";
                    if (accountState != AppleAccountState.Ready) HideProgress();
                }
                UpdatePrimaryAction();
            }
        }
    }

    internal static AppleAccountState ParseAccount(CommandResult result)
    {
        var fields = ParseObject(result.Output);
        object authenticated;
        if (result.Code != 0 || fields == null || !fields.TryGetValue("authenticated", out authenticated) || !(authenticated is bool))
            return AppleAccountState.Unavailable;
        object developerToken;
        return (bool)authenticated && fields.TryGetValue("has_auth_token", out developerToken) && developerToken is bool && (bool)developerToken
            ? AppleAccountState.Ready : AppleAccountState.SignIn;
    }

    private void UpdatePrimaryAction()
    {
        if (installing) return;
        setupTitle.Text = accountState == AppleAccountState.Ready ? "Cài lên iPhone" : "Apple ID";
        deviceStatus.ForeColor = Muted;
        signOut.Enabled = !checkingAccount && !signingIn && (accountState == AppleAccountState.Ready || needsReauthentication);
        install.Enabled = !checkingAccount && !signingIn;
        switch (accountState) {
        case AppleAccountState.SignIn:
            deviceStatus.Text = "Dùng Apple ID để ký KoBi cho iPhone.";
            install.Text = "Đăng nhập Apple ID";
            break;
        case AppleAccountState.Ready:
            deviceStatus.Text = usbConnected == true ? "Apple ID đã đăng nhập · Đã nhận USB" :
                usbConnected == false ? ConnectAction : "Đang dò USB…";
            deviceStatus.ForeColor = usbConnected == true ? AccentHover : Muted;
            install.Text = InstallAction;
            install.Enabled = !checkingAccount && !checkingPackage && !signingIn;
            break;
        case AppleAccountState.Unavailable:
            deviceStatus.Text = "Chưa mở được bộ ký. Giải nén lại KoBi Setup.";
            install.Text = "Kiểm tra lại";
            break;
        default:
            deviceStatus.Text = "Đang kiểm tra đăng nhập…";
            install.Text = "Đang kiểm tra…";
            install.Enabled = false;
            break;
        }
    }

    private async Task Install()
    {
        if (installing || checkingPackage || checkingAccount || accountState != AppleAccountState.Ready) return;
        if (selectedIpa == null) {
            ShowInstallStatus("Chọn IPA trong Tùy chọn khác.", Error);
            return;
        }

        installing = true;
        install.Enabled = chooseIpa.Enabled = false;
        signOut.Enabled = false;
        install.Text = "Đang chuẩn bị…";
        activeStep = InstallStep.Package;
        progressRow.Height = Px(174);
        progressSurface.Visible = true;
        RenderProgress();
        ShowInstallStatus("Đang kiểm tra gói cài…", Muted);
        try {
            try { await VerifyIpa(selectedIpa); }
            catch (InvalidOperationException) {
                ShowInstallStatus("Gói cài lỗi. Tải lại KoBi Setup.", Error);
                return;
            }

            Advance(InstallStep.Phone);
            ShowInstallStatus("Đang kiểm tra iPhone…", Muted);

            var listing = await RunSigner(15000, null, "devices", "--json");
            var serials = UsbSerials(listing);
            if (serials.Count == 0) {
                ShowInstallStatus("Cắm lại cáp và chọn Tin cậy nếu được hỏi.", Muted);
                return;
            }
            if (serials.Count > 1) {
                ShowInstallStatus("Chỉ cắm thiết bị bạn muốn cài.", Muted);
                return;
            }
            var serial = new List<string>(serials)[0];
            var device = await RunSigner(18000, null, "device-info", "--json", "--connection", "usb", "--udid", serial);
            var deviceInfo = ParseObject(device.Output);
            var product = Read(deviceInfo, "ProductType");
            if (device.Code != 0 || !String.Equals(Read(deviceInfo, "UniqueDeviceID"), serial, StringComparison.OrdinalIgnoreCase)) {
                ShowInstallStatus("Mở khóa và chọn Tin cậy trên iPhone.", Muted);
                return;
            }
            if (!product.StartsWith("iPhone", StringComparison.Ordinal) && !product.StartsWith("iPad", StringComparison.Ordinal)) {
                ShowInstallStatus("Kết nối iPhone hoặc iPad để cài KoBi.", Muted);
                return;
            }
            usbConnected = true;

            install.Text = "Đang cài…";
            Advance(InstallStep.Sign);
            ShowInstallStatus("Đang ký KoBi. Giữ nguyên cáp.", AccentHover);
            var progress = new Progress<string>(line => {
                if (!installing || isClosing) return;
                var update = ParseObject(line);
                if (Read(update, "event") == "progress" && Read(update, "phase") == "install") {
                    Advance(InstallStep.Transfer);
                    ShowInstallStatus("Đang cài lên iPhone…", AccentHover);
                }
            });
            var result = await RunSigner(360000, progress, "sideload", selectedIpa, "--json",
                "--connection", "usb", "--udid", serial, "--name", "KoBi", "--no-remove-extensions", "--no-remove-device-restrictions");
            if (Installed(result, serial)) {
                Advance(InstallStep.Done);
                var expires = FormatExpiry(Read(ParseObject(result.Output), "expires_at"));
                ShowInstallStatus("Đã cài. Mở KoBi trên iPhone." + expires, Success);
                return;
            }
            switch (InstallFailure(result)) {
            case "reauthentication_required":
                needsReauthentication = true;
                accountState = AppleAccountState.SignIn;
                HideProgress();
                ShowInstallStatus("Apple yêu cầu đăng nhập lại.", Muted);
                return;
            case "certificate_limit":
                ShowInstallStatus("Apple ID đã đạt giới hạn chứng chỉ ký. Đổi tài khoản trong Tùy chọn khác.", Error);
                return;
            }
            ShowInstallStatus("Chưa xác nhận đã cài. Kiểm tra iPhone trước khi thử lại.", Error);
        } catch (TimeoutException) {
            ShowInstallStatus("Hết thời gian chờ. Kiểm tra KoBi trên iPhone.", Error);
        } catch (Exception) {
            ShowInstallStatus("Kiểm tra USB rồi thử lại.", Error);
        } finally {
            installing = false;
            RenderProgress();
            chooseIpa.Enabled = true;
            UpdatePrimaryAction();
        }
    }

    private void ShowInstallStatus(string message, Color color)
    {
        installStatus.ForeColor = color;
        installStatus.Text = message;
    }

    private void HideProgress()
    {
        progressSurface.Visible = false;
        progressRow.Height = 0;
    }

    private void Advance(InstallStep step)
    {
        if (step <= activeStep) return;
        activeStep = step;
        RenderProgress();
    }

    private void RenderProgress()
    {
        for (var index = 0; index < progressLabels.Length; index++) {
            var label = progressLabels[index];
            if (index < (int)activeStep) {
                label.Text = "✓  Hoàn tất";
                label.ForeColor = Success;
            } else if (index == (int)activeStep) {
                label.Text = installing ? "Đang thực hiện" : installStatus.ForeColor == Error ? "Chưa hoàn tất" : "Cần thao tác";
                label.ForeColor = installing ? AccentHover : installStatus.ForeColor;
            } else {
                label.Text = "";
                label.ForeColor = Muted;
            }
        }
    }

    internal static string FormatExpiry(string value)
    {
        DateTimeOffset expiry;
        if (!DateTimeOffset.TryParseExact(value, new[] { "yyyy-MM-dd'T'HH:mm:ssK", "yyyy-MM-dd'T'HH:mm:ss.FFFFFFFK" },
            CultureInfo.InvariantCulture, DateTimeStyles.None, out expiry)) return "";
        return " Chữ ký hết hạn " + expiry.ToLocalTime().ToString("dd/MM/yyyy HH:mm", CultureInfo.InvariantCulture) + ".";
    }

    internal static HashSet<string> UsbSerials(CommandResult result)
    {
        if (result.Code != 0) throw new InvalidOperationException();
        var devices = new JavaScriptSerializer().DeserializeObject(result.Output) as object[];
        if (devices == null) throw new InvalidOperationException();
        var ids = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var device in devices) {
            var entry = device as Dictionary<string, object>;
            var serial = Read(entry, "serial");
            if (Read(entry, "connection_type").Equals("USB", StringComparison.OrdinalIgnoreCase) &&
                Regex.IsMatch(serial, @"\A(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{8}-[0-9a-fA-F]{16})\z"))
                ids.Add(serial);
        }
        return ids;
    }

    internal static bool Installed(CommandResult result, string serial)
    {
        var fields = ParseObject(result.Output);
        var team = Read(fields, "team_id");
        return result.Code == 0 && Read(fields, "status") == "installed" && Regex.IsMatch(team, @"\A[A-Z0-9]{10}\z") &&
            Read(fields, "bundle_id") == Bundle + "." + team &&
            Read(fields, "udid").Replace("-", "").Equals(serial.Replace("-", ""), StringComparison.OrdinalIgnoreCase);
    }

    internal static string InstallFailure(CommandResult result)
    {
        return result.Code == 0 ? "" : Read(ParseObject(result.Output), "status");
    }

    private static Dictionary<string, object> ParseObject(string data)
    {
        try { return new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(data); }
        catch (ArgumentException) { return null; }
        catch (InvalidOperationException) { return null; }
    }

    private Task<CommandResult> RunSigner(int timeout, IProgress<string> progress, params string[] args)
    {
        return RunSigner(timeout, progress, args, null);
    }

    private Task<CommandResult> RunSigner(int timeout, IProgress<string> progress, string[] args, string input)
    {
        var options = new List<string> { "-I", "-B", Path.Combine(root, "tools", "windows", "kobi-signer.py") };
        options.AddRange(args);
        var start = Hidden(signerPath, options.ToArray());
        var keys = new List<string>();
        foreach (string key in start.EnvironmentVariables.Keys)
            if (key.StartsWith("IPASIDE_", StringComparison.OrdinalIgnoreCase)) keys.Add(key);
        foreach (var key in keys) start.EnvironmentVariables.Remove(key);
        return RunCommand(start, timeout, progress, input);
    }

    private async Task PrepareLan()
    {
        lanPrepare.Enabled = lanOpen.Enabled = false;
        lanStatus.ForeColor = Muted;
        lanStatus.Text = "Đang chuẩn bị hồ sơ HTTPS…";
        try {
            var result = await RunScript("Start-CanhNoiLan.ps1", "-PrepareOnly", "-Json");
            if (Read(result, "state") != "prepared")
                throw new InvalidOperationException(Read(result, "reason"));
            profile = Read(result, "profile");
            if (!File.Exists(profile)) throw new FileNotFoundException("Không thấy hồ sơ HTTPS.");
            lanStatus.ForeColor = Accent;
            lanStatus.Text = "Đã tạo hồ sơ HTTPS.\r\n" + Read(result, "url");
            lanOpen.Enabled = true;
            next.Text = "Mở thư mục hồ sơ và làm theo hướng dẫn Wi-Fi.";
        } catch (Exception error) {
            lanStatus.ForeColor = Error;
            lanStatus.Text = "Chưa tạo được hồ sơ. " + error.Message;
        } finally { lanPrepare.Enabled = true; }
    }

    private async Task OpenVideo()
    {
        if (!videoStart.Enabled) return;
        videoStart.Enabled = false;
        videoStatus.ForeColor = Muted;
        videoStatus.Text = "Đang mở máy chủ video trên PC…";
        try {
            if (!await Task.Run(() => IsVideoReady())) {
                var start = Hidden(Path.Combine(root, "runtime", "node.exe"), Path.Combine(root, "server.mjs"));
                start.RedirectStandardOutput = start.RedirectStandardError = false;
                start.EnvironmentVariables.Remove("BABY_LAN_HOST");
                start.EnvironmentVariables["PORT"] = "8789";
                if (videoProcess != null) videoProcess.Dispose();
                videoProcess = Process.Start(start);
                for (var attempt = 0; attempt < 24; attempt++) {
                    if (videoProcess.HasExited) throw new InvalidOperationException("Kiểm tra cổng 8789 trên PC.");
                    if (await Task.Run(() => IsVideoReady())) break;
                    await Task.Delay(180);
                }
            }
            if (!await Task.Run(() => IsVideoReady())) throw new InvalidOperationException("Máy chủ chưa trả lời.");
            videoStop.Enabled = videoProcess != null && !videoProcess.HasExited;
            videoStatus.ForeColor = Accent;
            videoStatus.Text = "Phân tích video đang mở.\r\n" + VideoUrl;
            if (OpenTarget(VideoUrl)) next.Text = "Phân tích video đang mở trong trình duyệt.";
        } catch (Exception error) {
            StopVideo();
            videoStatus.ForeColor = Error;
            videoStatus.Text = "Không mở được trình phát. " + error.Message;
        } finally { videoStart.Enabled = true; }
    }

    private static bool IsVideoReady()
    {
        try {
            var request = (HttpWebRequest)WebRequest.Create(VideoUrl + "api/config");
            request.Proxy = null;
            request.Timeout = 450;
            request.ReadWriteTimeout = 450;
            request.AllowAutoRedirect = false;
            using (var reply = (HttpWebResponse)request.GetResponse())
            using (var body = new StreamReader(reply.GetResponseStream())) {
                var fields = new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(body.ReadToEnd());
                object mode;
                return reply.StatusCode == HttpStatusCode.OK && fields.TryGetValue("localFiles", out mode) && Object.Equals(mode, true);
            }
        } catch { return false; }
    }

    private void StopVideo()
    {
        if (videoProcess != null) {
            try { if (!videoProcess.HasExited) videoProcess.Kill(); }
            catch (Win32Exception) { }
            catch (InvalidOperationException) { }
            videoProcess.Dispose();
            videoProcess = null;
        }
        videoStop.Enabled = false;
    }

    private bool OpenTarget(string target)
    {
        try {
            Process.Start(new ProcessStartInfo(target) { UseShellExecute = true });
            return true;
        } catch (Exception error) {
            next.Text = "Không mở được mục này. " + error.Message;
            return false;
        }
    }

    private async Task<Dictionary<string, object>> RunScript(string script, params string[] arguments)
    {
        var system = Environment.SystemDirectory;
        var file = Path.Combine(root, "tools", "windows", script);
        var options = new List<string> { "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", file };
        options.AddRange(arguments);
        var result = await RunHidden(Path.Combine(system, "WindowsPowerShell", "v1.0", "powershell.exe"), options.ToArray());
        try { return new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(result.Output); }
        catch (Exception) { throw new InvalidOperationException("Công cụ Windows chưa trả được kết quả."); }
    }

    private Task<CommandResult> RunHidden(string executable, params string[] arguments)
    {
        return RunCommand(executable, 15000, null, arguments);
    }

    private Task<CommandResult> RunCommand(string executable, int timeout, IProgress<string> progress, params string[] arguments)
    {
        return RunCommand(Hidden(executable, arguments), timeout, progress, null);
    }

    private static Task<CommandResult> RunCommand(ProcessStartInfo start, int timeout, IProgress<string> progress, string input)
    {
        start.RedirectStandardInput = input != null;
        return Task.Run(() => {
            using (var process = new Process { StartInfo = start }) {
                process.ErrorDataReceived += delegate(object sender, DataReceivedEventArgs received) {
                    if (progress != null && received.Data != null) progress.Report(received.Data);
                };
                process.Start();
                process.BeginErrorReadLine();
                var stdout = process.StandardOutput.ReadToEndAsync();
                if (input != null) {
                    var data = Encoding.UTF8.GetBytes(input);
                    try {
                        process.StandardInput.BaseStream.Write(data, 0, data.Length);
                    } finally {
                        Array.Clear(data, 0, data.Length);
                        process.StandardInput.Close();
                    }
                }
                if (!process.WaitForExit(timeout)) {
                    process.Kill();
                    throw new TimeoutException();
                }
                process.WaitForExit();
                return new CommandResult { Code = process.ExitCode, Output = stdout.GetAwaiter().GetResult() };
            }
        });
    }

    private ProcessStartInfo Hidden(string executable, params string[] arguments)
    {
        var quoted = Array.ConvertAll(arguments, arg => "\"" + Regex.Replace(arg, @"(\\*)(""|$)", "$1$1$2") + "\"");
        return new ProcessStartInfo(executable, String.Join(" ", quoted)) {
            WorkingDirectory = root, UseShellExecute = false, CreateNoWindow = true,
            RedirectStandardOutput = true, RedirectStandardError = true
        };
    }

    private static string Read(Dictionary<string, object> fields, string key)
    {
        object value;
        return fields != null && fields.TryGetValue(key, out value) ? Convert.ToString(value) : "";
    }

    internal sealed class CommandResult
    {
        public int Code;
        public string Output;
    }

    private static TableLayoutPanel Stack(Color background, Padding padding)
    {
        var panel = new TableLayoutPanel {
            ColumnCount = 1, Dock = DockStyle.Fill, BackColor = background, Padding = padding, Margin = Padding.Empty
        };
        panel.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
        return panel;
    }

    private static void AddRow(TableLayoutPanel stack, Control control, int height)
    {
        var row = stack.RowCount++;
        stack.RowStyles.Add(new RowStyle(SizeType.Absolute, height));
        stack.Controls.Add(control, 0, row);
    }

    private static TableLayoutPanel SingleRow(int columns)
    {
        var grid = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = columns, RowCount = 1, Margin = Padding.Empty };
        grid.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        return grid;
    }

    private static Label LabelText(string text, float size, Color color, FontStyle weight = FontStyle.Regular)
    {
        return new Label {
            Text = text, Font = SetupFonts.Create(size, weight), ForeColor = color, Dock = DockStyle.Fill,
            TextAlign = ContentAlignment.MiddleLeft, Margin = Padding.Empty, UseMnemonic = false
        };
    }

    private static Label Value(string text)
    {
        return LabelText(text, 11, Muted);
    }

    private static Control Gap()
    {
        return new Panel { Margin = Padding.Empty };
    }

    private static Control BrandMark()
    {
        var mark = new PictureBox { Dock = DockStyle.Fill, SizeMode = PictureBoxSizeMode.Zoom, Margin = new Padding(0, 4, 8, 4) };
        using (var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("CanhNoi.Setup.Mark.png"))
        using (var image = Image.FromStream(stream))
            mark.Image = new Bitmap(image);
        mark.Disposed += delegate { mark.Image.Dispose(); };
        return mark;
    }

    private static Control BrandHeader()
    {
        var brand = SingleRow(3);
        brand.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, 44));
        brand.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        brand.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
        brand.Controls.Add(BrandMark(), 0, 0);
        var wordmark = LabelText("KoBi", 15, Ink, FontStyle.Bold);
        wordmark.AutoSize = true;
        brand.Controls.Add(wordmark, 1, 0);
        var team = LabelText("Neko Core", 9, Muted);
        team.Padding = new Padding(12, 0, 0, 0);
        brand.Controls.Add(team, 2, 0);
        return brand;
    }

    private static LinkLabel ActionLink(string text)
    {
        return new LinkLabel {
            Text = text, Dock = DockStyle.Fill, TextAlign = ContentAlignment.MiddleLeft, Font = SetupFonts.Create(10, FontStyle.Bold),
            LinkColor = AccentHover, ActiveLinkColor = Accent, LinkBehavior = LinkBehavior.HoverUnderline, Margin = Padding.Empty
        };
    }

    private static Control Surface(Control content)
    {
        var surface = new Panel { Dock = DockStyle.Fill, BackColor = Line, Padding = new Padding(1), Margin = Padding.Empty };
        surface.Controls.Add(content);
        return surface;
    }

    private static FlowLayoutPanel Actions(params Button[] buttons)
    {
        var row = new FlowLayoutPanel { Dock = DockStyle.Fill, WrapContents = false, Margin = Padding.Empty };
        row.Controls.AddRange(buttons);
        return row;
    }

    private static Button ButtonText(string label, bool primary)
    {
        var button = new Button {
            Text = label, AutoSize = true, Font = SetupFonts.Create(10, FontStyle.Bold),
            FlatStyle = FlatStyle.Flat, ForeColor = primary ? White : Ink,
            BackColor = primary ? Accent : White, Padding = new Padding(14, 0, 14, 0),
            Margin = new Padding(0, 0, 8, 0), MinimumSize = new Size(primary ? 147 : 74, primary ? 42 : 34),
            UseVisualStyleBackColor = false
        };
        button.FlatAppearance.BorderColor = primary ? Accent : Line;
        button.FlatAppearance.MouseOverBackColor = primary ? AccentHover : Canvas;
        button.FlatAppearance.MouseDownBackColor = primary ? Color.FromArgb(6, 64, 146) : Color.FromArgb(222, 236, 255);
        return button;
    }
}

internal sealed class SetupFonts : IDisposable
{
    private const uint ProcessPrivate = 0x10;
    private readonly PrivateFontCollection fonts = new PrivateFontCollection();
    private readonly List<string> registered = new List<string>();
    private static FontFamily family;

    internal SetupFonts(string directory)
    {
        foreach (var name in new[] { "Allo-Regular.otf", "Allo-Bold.otf" }) {
            var path = Path.Combine(directory, name);
            if (!File.Exists(path) || AddFontResourceEx(path, ProcessPrivate, IntPtr.Zero) == 0) continue;
            registered.Add(path);
            fonts.AddFontFile(path);
        }
        foreach (var loaded in fonts.Families) {
            if (loaded.Name == "Allo") family = loaded;
            else loaded.Dispose();
        }
    }

    internal static Font Create(float size, FontStyle style = FontStyle.Regular)
    {
        return family != null && family.IsStyleAvailable(style)
            ? new Font(family, size, style)
            : new Font("Segoe UI", size, style);
    }

    public void Dispose()
    {
        if (family != null) family.Dispose();
        family = null;
        fonts.Dispose();
        foreach (var path in registered) RemoveFontResourceEx(path, ProcessPrivate, IntPtr.Zero);
    }

    [DllImport("gdi32.dll", CharSet = CharSet.Unicode)]
    private static extern int AddFontResourceEx(string path, uint flags, IntPtr reserved);

    [DllImport("gdi32.dll", CharSet = CharSet.Unicode)]
    private static extern bool RemoveFontResourceEx(string path, uint flags, IntPtr reserved);
}
