<%@ Page Language="C#" %>
<%@ Import Namespace="System.IO" %>
<script runat="server">
    // GAKY MFG MES - "Document / drawing upload" portal.
    // DELIBERATELY VULNERABLE (GOAD Castelblack-style): no extension/content
    // validation, saves into a web-executable directory -> upload an .aspx web
    // shell to /uploads/ and browse to it for RCE as the IIS app-pool identity.
    protected void DoUpload(object sender, EventArgs e)
    {
        if (fileUpload.HasFile)
        {
            string dir = Server.MapPath("~/uploads/");
            if (!Directory.Exists(dir)) { Directory.CreateDirectory(dir); }
            string dest = Path.Combine(dir, Path.GetFileName(fileUpload.FileName));
            fileUpload.SaveAs(dest);   // no filtering on purpose
            result.Text = "Saved to /uploads/" + Path.GetFileName(fileUpload.FileName);
        }
        else
        {
            result.Text = "No file selected.";
        }
    }
</script>
<!DOCTYPE html>
<html>
<head><title>MFG MES - Document Upload</title></head>
<body style="font-family:Segoe UI,Arial,sans-serif;max-width:640px;margin:40px auto;">
    <h2>GAKY Manufacturing - MES Document Upload</h2>
    <p>Upload production drawings, work orders and supplier documents.</p>
    <form id="f" runat="server">
        <asp:FileUpload ID="fileUpload" runat="server" />
        <asp:Button ID="btn" runat="server" Text="Upload" OnClick="DoUpload" />
        <p><asp:Label ID="result" runat="server" ForeColor="#0a6" /></p>
    </form>
    <hr/>
    <small>Uploaded files: <a href="uploads/">/uploads/</a></small>
</body>
</html>
