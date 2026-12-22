Imports System
Imports System.IO
Imports System.Text
Imports Microsoft.VisualBasic
Imports System.Diagnostics
Imports System.Threading.Tasks
Imports System.Windows.Forms

Namespace kotor_tool
    Partial Public Class frmMain
        Private unrealSendBusy As Boolean

        Private Async Sub SendEffectToUnreal(ByVal sender As Object, ByVal e As EventArgs)
            ' Quick sends default to geometry only, including static module/area models.
            ' Animated imports remain an explicit choice in the model viewer.
            Await SendEffectToUnrealAsync(modelPreviewNode)
        End Sub

        Private Async Function SendEffectToUnrealAsync(ByVal node As KotorTreeNode) As Task
            If unrealSendBusy OrElse modelPreviewBusy OrElse node Is Nothing Then Return
            unrealSendBusy = True
            modelPreviewBusy = True
            Dim meter As New frmProgressMeter()
            Dim job As String = Nothing
            Try
                meter.OperationTitle = "Send FX to Unreal Engine 5.6.1"
                meter.message = node.ResRef
                meter.maxvalue = 100
                meter.AllowCancel = False
                meter.ControlBox = True
                meter.Show(Me)
                Dim game As Integer = NodeTreeRootIndex(node)
                If game < 0 OrElse game > 1 Then Throw New InvalidDataException("The model has no game context.")
                Dim root As String = UnrealRegisterApplicationDirectory(Application.StartupPath)
                Dim queue As String = Path.Combine(root, "jobs")
                Directory.CreateDirectory(queue)
                meter.status = "Connecting to Unreal FX listener"
                Dim heartbeat As String = Path.Combine(root, "listener.alive")
                Dim startup As DateTime = DateTime.UtcNow.AddSeconds(8)
                Do While Not UnrealListenerAlive(heartbeat)
                    If meter.IsDisposed OrElse IsDisposed Then Return
                    If DateTime.UtcNow > startup Then Throw New TimeoutException("Open the destination project in Unreal Engine 5.6.1 with the KotOR FX Listener plugin enabled. Copy Tools\Unreal\KotorFX into the project's Plugins folder, enable it and restart Unreal.")
                    Await Task.Delay(300)
                Loop
                meter.AppendDetail("Destination: " & File.ReadAllText(heartbeat))
                meter.progress = 10
                meter.status = "Extracting MDL and MDX"
                job = Path.Combine(queue, Guid.NewGuid().ToString("N"))
                Directory.CreateDirectory(job)
                Dim mdl As Byte() = ReadPreviewResource(node, node.ResRef, 2002, True)
                Dim mdx As Byte() = ReadPreviewResource(node, node.ResRef, 3008, False)
                If mdl Is Nothing OrElse mdx Is Nothing Then Throw New InvalidDataException("The model or companion MDX is missing.")
                Dim input As String = Path.Combine(job, "model.mdl")
                Dim ascii As String = Path.Combine(job, "model-ascii.mdl")
                File.WriteAllBytes(input, mdl)
                File.WriteAllBytes(Path.Combine(job, "model.mdx"), mdx)
                Dim manager As New clsPluginManager()
                manager.LoadPlugins()
                Dim plugin As clsPluginDefinition = manager.FindPluginForResource("mdl", "decompile")
                If plugin Is Nothing Then Throw New InvalidOperationException("Install and enable the MDLOps plugin first.")
                meter.progress = 25
                meter.status = "Converting model with MDLOps"
                Dim result As clsPluginExecutionResult = manager.ExecutePlugin(plugin, input, ascii, game + 1, "model.mdl", "model", "mdl", "decompile", "")
                If result Is Nothing OrElse Not result.Success OrElse Not File.Exists(ascii) Then Throw New InvalidOperationException("MDLOps could not prepare the ASCII model.")
                meter.progress = 50
                meter.status = "Preparing textures"
                Dim text As String = File.ReadAllText(ascii)
                If Not System.Text.RegularExpressions.Regex.IsMatch(text, "(?im)^\s*node\s+emitter\s+") Then Throw New InvalidDataException("This model has no particle emitters. Send FX to Unreal requires an emitter model.")
                Dim names As New System.Collections.Generic.HashSet(Of String)(StringComparer.OrdinalIgnoreCase)
                For Each match As System.Text.RegularExpressions.Match In System.Text.RegularExpressions.Regex.Matches(text, "(?im)^\s*texture\s+([a-zA-Z0-9_-]{1,64})\s*$")
                    Dim name As String = match.Groups(1).Value
                    If name.Equals("null", StringComparison.OrdinalIgnoreCase) OrElse Not names.Add(name) Then Continue For
                    Dim image As Byte() = PreviewTexture(node, game, job, name)
                    If image Is Nothing Then Throw New FileNotFoundException("Emitter texture not found: " & name)
                Next
                If meter.IsDisposed OrElse IsDisposed Then Return
                If Not UnrealListenerAlive(heartbeat) Then Throw New IOException("Unreal listener disconnected during preparation. Open the destination project and retry.")
                If Not System.Text.RegularExpressions.Regex.IsMatch(node.ResRef, "\A[a-zA-Z0-9_-]{1,64}\z") Then Throw New InvalidDataException("Unsafe model resource name.")
                meter.progress = 65
                meter.status = "Waiting for Unreal to create Niagara assets"
                Dim request As String = "{""protocol"":""KotorFX/1"",""game"":" & (game + 1).ToString(Globalization.CultureInfo.InvariantCulture) & ",""resref"":""" & node.ResRef & """}"
                File.WriteAllText(Path.Combine(job, "request.tmp"), request, New UTF8Encoding(False))
                File.Move(Path.Combine(job, "request.tmp"), Path.Combine(job, "request.ready"))
                Dim deadline As DateTime = DateTime.UtcNow.AddMinutes(10)
                Dim lastImportStage As String = String.Empty
                Do
                    If meter.IsDisposed OrElse IsDisposed Then Return
                    Dim stagePath As String = Path.Combine(job, "progress.txt")
                    Try
                        If File.Exists(stagePath) Then
                            Dim stage As String = File.ReadAllText(stagePath)
                            If stage.Length > 0 AndAlso stage <> lastImportStage Then
                                lastImportStage = stage
                                meter.status = stage
                            End If
                        End If
                    Catch ex As IOException
                        ' The listener may be replacing its stage text during this poll.
                    End Try
                    Dim response As String = Path.Combine(job, "result.txt")
                    If File.Exists(response) Then
                        Dim answer As String = File.ReadAllText(response)
                        If Not answer.StartsWith("OK" & vbLf, StringComparison.Ordinal) Then Throw New InvalidOperationException(answer)
                        meter.progress = 100
                        meter.status = "Created Niagara assets for " & node.ResRef
                        meter.AppendDetail(answer)
                        meter.AppendDetail("Source assets and conversion report retained in " & job)
                        meter.OperationSubtitle = "Review conversion warnings above, then close this window."
                        Exit Do
                    End If
                    If File.Exists(Path.Combine(job, "request.working")) Then meter.progress = 80
                    If DateTime.UtcNow > deadline Then Throw New TimeoutException("UnrealFX has not confirmed completion. Check Unreal before retrying; an import already started may still finish.")
                    Await Task.Delay(300)
                Loop
            Catch ex As System.Exception
                If Not meter.IsDisposed Then
                    meter.status = "Send failed: " & ex.Message
                    meter.AppendDetail(ex.ToString())
                    meter.OperationSubtitle = "Close this progress window when finished."
                End If
            Finally
                ' Withdraw only unclaimed work; never delete assets referenced by an Unreal import.
                If job IsNot Nothing Then
                    Try
                        File.Delete(Path.Combine(job, "request.ready"))
                    Catch ex As IOException
                    Catch ex As UnauthorizedAccessException
                    End Try
                End If
                modelPreviewBusy = False
                unrealSendBusy = False
            End Try
        End Function

        Private Shared Function UnrealRegisterApplicationDirectory(ByVal applicationDirectory As String) As String
            Dim folder As String = Path.GetFullPath(applicationDirectory)
            Dim root As String = Path.Combine(folder, "working", "UnrealFX")
            ' Use the same application-local working folder as GetWorkingDirectoryPath.
            ' A write failure must not fall back to the user profile.
            Directory.CreateDirectory(root)
            Using userKey As Microsoft.Win32.RegistryKey = Microsoft.Win32.RegistryKey.OpenBaseKey(Microsoft.Win32.RegistryHive.CurrentUser, Microsoft.Win32.RegistryView.Registry64)
                Using bridgeKey As Microsoft.Win32.RegistryKey = userKey.CreateSubKey("Software\KotOR Tool\UnrealFX")
                    bridgeKey.SetValue("ApplicationDirectory", folder, Microsoft.Win32.RegistryValueKind.String)
                End Using
            End Using
            Return root
        End Function

        Private Shared Function UnrealListenerAlive(ByVal heartbeat As String) As Boolean
            Return File.Exists(heartbeat) AndAlso DateTime.UtcNow.Subtract(File.GetLastWriteTimeUtc(heartbeat)).TotalSeconds < 5
        End Function
    End Class
End Namespace
