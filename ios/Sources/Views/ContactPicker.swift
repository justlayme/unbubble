import ContactsUI
import SwiftUI

extension View {
    /// Apple's own contact picker. It runs outside the app and hands over the one number or
    /// email that is tapped and nothing else, so Unbubble never asks for access to Contacts.
    func contactPicker(isPresented: Binding<Bool>, picked: @escaping (_ numberOrEmail: String) -> Void) -> some View {
        background(ContactPicker(isPresented: isPresented, picked: picked).accessibilityHidden(true))
    }
}

/// The picker can't be a sheet's own content: it has to be presented by a controller, which
/// this is, with nothing in it.
private struct ContactPicker: UIViewControllerRepresentable {
    @Binding var isPresented: Bool
    let picked: (String) -> Void

    func makeCoordinator() -> Coordinator { Coordinator() }

    func makeUIViewController(context: Context) -> UIViewController {
        let host = UIViewController()
        host.view.isUserInteractionEnabled = false
        host.view.backgroundColor = .clear
        return host
    }

    func updateUIViewController(_ host: UIViewController, context: Context) {
        let coordinator = context.coordinator
        coordinator.picked = picked
        coordinator.closed = { isPresented = false }
        guard isPresented else {
            if let picker = coordinator.picker { picker.dismiss(animated: true) }
            coordinator.picker = nil
            return
        }
        guard coordinator.picker == nil else { return }
        let picker = CNContactPickerViewController()
        picker.delegate = coordinator
        picker.displayedPropertyKeys = [CNContactPhoneNumbersKey, CNContactEmailAddressesKey]
        picker.predicateForEnablingContact = NSPredicate(format: "phoneNumbers.@count > 0 OR emailAddresses.@count > 0")
        // A tap on a person opens their card; a tap on a number or an email there picks it.
        picker.predicateForSelectionOfContact = NSPredicate(value: false)
        picker.predicateForSelectionOfProperty = NSPredicate(format: "key == 'phoneNumbers' OR key == 'emailAddresses'")
        coordinator.picker = picker
        // The view may not be in a window yet on the pass that asks for this.
        Task { @MainActor in
            guard coordinator.picker === picker, host.view.window != nil else { coordinator.done(); return }
            host.present(picker, animated: true)
        }
    }

    @MainActor
    final class Coordinator: NSObject, @preconcurrency CNContactPickerDelegate {
        var picker: CNContactPickerViewController?
        var picked: (String) -> Void = { _ in }
        var closed: () -> Void = {}

        func contactPicker(_ picker: CNContactPickerViewController, didSelect property: CNContactProperty) {
            if let value = (property.value as? CNPhoneNumber)?.stringValue ?? property.value as? String { picked(value) }
            done()
        }

        func contactPickerDidCancel(_ picker: CNContactPickerViewController) { done() }

        /// The picker closes itself.
        func done() {
            picker = nil
            closed()
        }
    }
}
