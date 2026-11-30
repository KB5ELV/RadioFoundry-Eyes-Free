# What Windows bound to the radio's debug link device (1FC9:0094).
# Run in PowerShell on the computer that cannot see the radio:
#   powershell -ExecutionPolicy Bypass -File check-usb.ps1
Get-PnpDevice -PresentOnly |
  Where-Object { $_.InstanceId -like '*VID_1FC9&PID_0094*' } |
  ForEach-Object {
    "节点    : $($_.InstanceId)"
    "类别    : $($_.Class)"
    "状态    : $($_.Status)"
    "驱动服务: $($_.Service)"
    "名称    : $($_.FriendlyName)"
    ""
  }
"--- 诊断 ---"
$dev = @(Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -like '*VID_1FC9&PID_0094*' })
if ($dev.Count -eq 0) {
  "没有找到设备：电台没插、没开机，或者不是 1FC9:0094。"
} elseif ($dev | Where-Object { $_.Service -eq 'WINUSB' }) {
  "找到 WINUSB：Zadig 把 WinUSB 装到了电台的串口设备上。"
  "修法：设备管理器里右键这个设备 -> 卸载设备 -> 勾选「删除此设备的驱动程序」 -> 拔插数据线。"
} elseif ($dev | Where-Object { $_.Class -eq 'Ports' }) {
  "已经在 Ports 类别下：这应该是好的。看它有没有 COM 号。"
} else {
  "驱动服务是 $($dev[0].Service)，不是串口驱动。按上面的修法卸载重装。"
}
