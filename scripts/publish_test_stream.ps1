$ErrorActionPreference = "Stop"

$SamplePath = Join-Path $PSScriptRoot "..\samples\test.mp4"
if (-not (Test-Path $SamplePath)) {
    Write-Error "Missing samples\test.mp4. Place a 1-2 minute MP4 file at samples\test.mp4 first."
    exit 1
}

$RtspTarget = "rtsp://localhost:8554/test"
Write-Host "Publishing $SamplePath in a loop to $RtspTarget ..."

if (Get-Command ffmpeg -ErrorAction SilentlyContinue) {
    ffmpeg -re -stream_loop -1 -i $SamplePath -c copy -f rtsp -rtsp_transport tcp $RtspTarget
} else {
    Write-Host "ffmpeg not found on host PATH; using Dockerized ffmpeg..."
    $ResolvedSample = (Resolve-Path $SamplePath).Path
    docker run --rm --network host -v "${ResolvedSample}:/input/test.mp4:ro" jrottenberg/ffmpeg:6.1-alpine `
        -re -stream_loop -1 -i /input/test.mp4 -c copy -f rtsp -rtsp_transport tcp $RtspTarget
}
