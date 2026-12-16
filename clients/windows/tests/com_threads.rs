//! Regression: the real backends can be made again on a new thread after the
//! first thread that initialized COM has exited. Before `win::init` kept the
//! MTA alive, the second `WinCapture::new` crashed with
//! STATUS_ACCESS_VIOLATION (a cached WinRT factory outlived its apartment).
//! Nothing is captured or posted: only the devices and COM objects are made.
#![cfg(windows)]

use freedive_windows::win;

fn make_backends() {
    win::init().unwrap();
    let capture = win::capture::WinCapture::new(None).unwrap();
    let ax = win::ax::WinAx::new().unwrap();
    let jpeg = win::jpeg::Jpeg::new().unwrap();
    drop((capture, ax, jpeg));
}

#[test]
fn backends_survive_the_first_com_thread_exiting() {
    std::thread::spawn(make_backends).join().unwrap();
    std::thread::spawn(make_backends).join().unwrap();
}
