import SwiftUI

/// LEKAS's face (components.md, The face): an `ink.primary` squircle with two `bg.canvas` capsule eyes, drawn on a
/// 20-unit grid and scaled. Three poses for now: idle, working and waiting. Accessibility hidden.
struct Face: View {
    enum Pose: Equatable {
        case idle, working, waiting
    }

    let pose: Pose
    let size: CGFloat

    var body: some View {
        FaceShape(pose: pose, eyeWidth: size <= 16 ? 3.5 : 3.0)
            .fill(Tokens.inkPrimary, style: FillStyle(eoFill: true))
            .frame(width: size, height: size)
            .overlay(alignment: .topTrailing) {
                if pose == .waiting {
                    Circle()
                        .fill(Tokens.signalWaiting)
                        .frame(width: size / 4, height: size / 4)
                        .overlay(Circle().stroke(Tokens.bgCanvas, lineWidth: size * 0.075))
                        .offset(x: size / 8 - size / 10, y: size / 10 - size / 8)
                }
            }
            .animation(Tokens.house(0.30), value: pose)
            .accessibilityHidden(true)
    }
}

/// The tile with the eyes cut out (even-odd fill), so the eyes show whatever is behind: the canvas.
struct FaceShape: Shape {
    var pose: Face.Pose
    var eyeWidth: CGFloat

    func path(in rect: CGRect) -> Path {
        let unit = rect.width / 20
        let (width, height, dx, dy): (CGFloat, CGFloat, CGFloat, CGFloat) =
            switch pose {
            case .idle: (eyeWidth, 6, 0, 0)
            case .working: (eyeWidth, 6, -1, -1)
            case .waiting: (3.5, 6.5, 0, 0)
            }
        var path = Path(roundedRect: rect, cornerRadius: 6 * unit, style: .continuous)
        for centerX in [6.0, 14.0] {
            let eye = CGRect(
                x: (centerX + dx - width / 2) * unit, y: (9 + dy - height / 2) * unit, width: width * unit,
                height: height * unit)
            path.addRoundedRect(in: eye, cornerSize: CGSize(width: width / 2 * unit, height: width / 2 * unit))
        }
        return path
    }
}
