import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ApplicationWindow {
    id: win
    width: 1280; height: 880
    minimumWidth: 800; minimumHeight: 560
    visible: true
    title: "창동성당 · 청년 전례"
    font.family: "SUIT"
    font.pixelSize: 15
    property var s: backend.state
    property int page: 0
    property bool expandedNav: width >= 1050
    property bool dark: s.theme === "dark" || (s.theme === "system" && backend.systemDark)
    property color brandMain: "#B96349"
    property color brandSecondary: "#E1AD91"
    property color brandBackground: "#F7F0E4"
    property color brandInk: "#53483F"
    property color ink: dark ? brandBackground : brandInk
    property color muted: dark ? "#D6BFAE" : "#796A5E"
    property color surface: dark ? "#3A302A" : "#FFFAF3"
    property color canvas: dark ? "#2B231E" : brandBackground
    property color line: dark ? "#6B5144" : "#DEC6B5"
    property color accent: brandMain
    property color accentText: dark ? brandSecondary : "#944B35"
    property color tint: dark ? "#50372D" : brandSecondary
    property color sidebar: dark ? "#332821" : "#F0DDCC"
    property color rowSurface: dark ? "#352B25" : "#FBF4EA"
    property color warningInk: dark ? brandSecondary : "#8A5039"
    property var editing: ({candidates: []})
    property var reviewing: ({rows: [], missing: [], additions: []})
    property var attending: ({})
    property var memberEditing: ({})
    property var eventEditing: ({})
    property var pending: ({})
    property string errorTitle: ""
    property string errorDetail: ""
    property int calendarYear: s.year || 2026
    property int calendarMonth: (s.month || 1) - 1
    color: canvas
    palette.window: canvas
    palette.windowText: ink
    palette.text: ink
    palette.base: surface
    palette.button: surface
    palette.buttonText: ink
    palette.highlight: accent
    palette.accent: accent
    palette.link: accentText
    palette.placeholderText: muted
    palette.highlightedText: "#ffffff"

    function act(action, data) { backend.perform(action, data || {}); }
    function shiftMonth(delta) {
        let d = new Date(s.year, s.month - 1 + delta, 1);
        act("month", {year: d.getFullYear(), month: d.getMonth() + 1});
    }
    function nextAction() {
        if (!s.hasData || s.mustRefresh) {
            if (s.hasAccount) act("import_google"); else act("open_excel");
        } else if (!s.hasDraft || s.stale) act("generate");
        else act("preview", {destination: s.source === "google" ? "google" : "excel"});
    }
    function nextLabel() {
        if (!s.hasData || s.mustRefresh) return s.hasAccount ? "최신 참석표 가져오기" : "Excel 참석표 열기";
        if (s.stale) return "변경된 자료로 다시 배정하기";
        if (!s.hasDraft) return "자동으로 배정하기";
        return s.source === "google" ? "결과 확인하고 올리기" : "결과 확인하고 Excel 저장";
    }
    function openMember(member) {
        memberEditing = member || {};
        memberName.text = member ? member.name : "";
        baptism.text = member ? member.baptism : "";
        attendanceName.text = member ? member.attendance_name : "";
        scheduleName.text = member ? member.schedule_name : "";
        memberActive.checked = member ? !!member.active : true;
        memberCommentator.checked = member ? !!member.commentator : false;
        memberReader.checked = member ? !!member.reader : false;
        memberDialog.open();
    }
    function openEvent(event) {
        eventEditing = event || {};
        eventDate.text = event ? event.day : Qt.formatDate(new Date(s.year, s.month - 1, 1), "yyyy-MM-dd");
        eventTitle.text = event ? event.title : "";
        readerCount.currentIndex = event ? event.readers : 2;
        eventDialog.open();
    }
    onClosing: function(close) { close.accepted = backend.close(); }
    Component.onCompleted: backend.startup()

    component Card: Frame {
        padding: 20
        background: Rectangle { color: win.surface; radius: 12; border.color: win.line; border.width: 1 }
    }
    component Heading: Label {
        color: win.ink; font.pixelSize: 20; font.weight: Font.DemiBold
        wrapMode: Text.WordWrap
    }
    component Hint: Label {
        color: win.muted; font.pixelSize: 14; wrapMode: Text.WordWrap
    }
    component Primary: Button {
        highlighted: true; font.pixelSize: 15; implicitHeight: 42
        leftPadding: 18; rightPadding: 18
    }
    component SoftButton: Button {
        implicitHeight: 40; font.pixelSize: 14
        leftPadding: 14; rightPadding: 14
    }
    component Stat: Card {
        property string caption: ""
        property string value: ""
        ColumnLayout {
            anchors.fill: parent; spacing: 8
            Hint { text: caption }
            Label { text: value; color: win.ink; font.pixelSize: 28; font.weight: Font.DemiBold }
        }
    }
    component RoleCell: Button {
        property var entry: ({})
        text: (entry.name || "미배정") + (entry.locked ? " · 유지" : "")
        implicitHeight: 44
        font.pixelSize: 14
        flat: true
        palette.buttonText: entry.name ? win.ink : win.warningInk
        Accessible.name: (entry.day || "") + " " + (entry.role || "") + " " + text
        onClicked: win.act("edit_assignment", {day: entry.day, role: entry.role})
        ToolTip.visible: hovered
        ToolTip.text: entry.locked ? "이미 구글 시트에 있는 담당자입니다" : "눌러서 담당자 선택"
    }

    RowLayout {
        anchors.fill: parent; spacing: 0
        Rectangle {
            Layout.fillHeight: true
            Layout.preferredWidth: win.expandedNav ? 210 : 96
            color: win.sidebar
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 14; spacing: 8
                Label {
                    Layout.fillWidth: true; Layout.topMargin: 18; Layout.bottomMargin: 22
                    text: win.expandedNav ? "창동성당\n청년연합회 전례단" : "창동성당\n청년연합회\n전례단"
                    wrapMode: Text.WrapAnywhere
                    Accessible.name: "창동성당 청년연합회 전례단"
                    color: win.ink; font.pixelSize: win.expandedNav ? 21 : 18; font.weight: Font.DemiBold
                }
                Repeater {
                    model: ["이번 달 전례", "구성원", "참석표", "미사 일정", "설정·도움말"]
                    delegate: Button {
                        required property string modelData
                        required property int index
                        Layout.fillWidth: true
                        implicitHeight: 48
                        text: win.expandedNav ? modelData : ["홈", "구성원", "참석표", "일정", "설정"][index]
                        flat: win.page !== index
                        highlighted: win.page === index
                        onClicked: win.page = index
                        Accessible.name: modelData
                    }
                }
                Item { Layout.fillHeight: true }
                Hint { Layout.fillWidth: true; visible: win.expandedNav; text: "한 달의 봉사를\n함께 준비합니다." }
                SoftButton { Layout.fillWidth: true; text: "사용 안내"; onClicked: win.act("help") }
            }
        }

        ColumnLayout {
            Layout.fillWidth: true; Layout.fillHeight: true; spacing: 0
            Frame {
                Layout.fillWidth: true
                padding: 20
                background: Rectangle { color: win.canvas }
                RowLayout {
                    anchors.fill: parent; spacing: 10
                    ToolButton { text: "‹"; font.pixelSize: 25; enabled: !backend.busy; onClicked: win.shiftMonth(-1); Accessible.name: "이전 달" }
                    Button { text: s.year + "년 " + s.month + "월"; flat: true; font.pixelSize: 23; font.weight: Font.DemiBold; enabled: !backend.busy; onClicked: {yearSelect.currentIndex = s.year - 2020; monthSelect.currentIndex = s.month - 1; monthDialog.open();} }
                    ToolButton { text: "›"; font.pixelSize: 25; enabled: !backend.busy; onClicked: win.shiftMonth(1); Accessible.name: "다음 달" }
                    Item { Layout.fillWidth: true }
                    Label { text: backend.busy ? "작업 중" : (s.stale ? "재배정 필요" : s.sourceLabel); color: win.muted; font.pixelSize: 14 }
                }
            }
            ProgressBar { Layout.fillWidth: true; indeterminate: true; visible: backend.busy; implicitHeight: 3 }
            ScrollView {
                id: scroll
                Layout.fillWidth: true; Layout.fillHeight: true
                clip: true
                contentWidth: availableWidth
                enabled: !backend.busy
                ColumnLayout {
                    id: content
                    width: scroll.availableWidth
                    spacing: 16
                    property real innerWidth: width - 40

                    // Home and monthly allocation.
                    ColumnLayout {
                        visible: win.page === 0
                        Layout.fillWidth: true; Layout.leftMargin: 20; Layout.rightMargin: 20
                        spacing: 16
                        Heading { text: "이번 달 전례를 준비해요" }
                        Hint { Layout.fillWidth: true; text: s.importedAt ? s.sourceLabel + (s.sourceDetail ? " · " + s.sourceDetail : "") + " · 가져온 시각 " + s.importedAt : "참석표를 가져오면 이번 달 배정을 시작할 수 있어요." }
                        GridLayout {
                            Layout.fillWidth: true; columns: content.innerWidth >= 850 ? 4 : 2; columnSpacing: 12; rowSpacing: 12
                            Stat { Layout.fillWidth: true; caption: "이번 달 미사"; value: s.eventCount + "회" }
                            Stat { Layout.fillWidth: true; caption: "참석 응답"; value: s.responseCount + " / " + s.responseTotal }
                            Stat { Layout.fillWidth: true; caption: "아직 비어 있는 자리"; value: s.missingCount + "자리" }
                            Stat { Layout.fillWidth: true; caption: "등록된 구성원"; value: (s.members || []).length + "명" }
                        }
                        Card {
                            Layout.fillWidth: true
                            ColumnLayout {
                                anchors.fill: parent; spacing: 12
                                Heading { text: !s.hasData ? "참석표부터 열어 주세요" : s.mustRefresh ? "구글 시트의 결과를 확인해 주세요" : s.stale ? "변경된 내용을 확인해 주세요" : s.hasDraft ? "배정 결과를 살펴볼 차례예요" : "응답과 자격을 확인하고 배정하세요" }
                                Hint { Layout.fillWidth: true; text: s.notice || "배정 초안을 확인한 뒤 직접 올리기를 눌러야 구글 시트에 반영됩니다." }
                                Flow {
                                    Layout.fillWidth: true; width: parent.width; spacing: 8
                                    Primary { text: win.nextLabel(); enabled: !s.hasData || s.mustRefresh || !s.hasDraft || s.stale || s.canPublish; onClicked: win.nextAction() }
                                    SoftButton { visible: s.hasAccount; text: "최신 참석표 가져오기"; onClicked: win.act("import_google") }
                                    SoftButton { text: "공개 링크로 가져오기"; onClicked: win.act("public_dialog") }
                                    SoftButton { text: "Excel 참석표 열기"; onClicked: win.act("open_excel") }
                                    SoftButton { visible: !s.hasAccount; text: "Google 연결하기"; onClicked: win.page = 4 }
                                }
                            }
                        }
                        Card {
                            visible: s.hasData
                            Layout.fillWidth: true
                            ColumnLayout {
                                anchors.fill: parent; spacing: 12
                                RowLayout {
                                    Layout.fillWidth: true
                                    Heading { text: "전례 배정표"; Layout.fillWidth: true }
                                    SoftButton { text: "다시 배정"; enabled: !s.mustRefresh; onClicked: win.act("generate") }
                                    SoftButton { text: "되돌리기"; enabled: !!s.canUndo; onClicked: win.act("undo") }
                                }
                                Hint { Layout.fillWidth: true; text: "담당자 이름을 누르면 수정할 수 있어요. ‘유지’ 표시는 기존 담당자입니다." }
                                Repeater {
                                    model: s.events || []
                                    delegate: Frame {
                                        id: massRow
                                        required property var modelData
                                        Layout.fillWidth: true; padding: 12
                                        background: Rectangle { radius: 8; color: win.rowSurface; border.color: win.line }
                                        ColumnLayout {
                                            anchors.fill: parent; spacing: 6
                                            RowLayout {
                                                Layout.fillWidth: true
                                                Label { text: massRow.modelData.day; font.weight: Font.DemiBold; color: win.ink }
                                                Hint { Layout.fillWidth: true; text: massRow.modelData.title; elide: Text.ElideRight; maximumLineCount: 1 }
                                                Label { text: massRow.modelData.missing ? massRow.modelData.missing + "자리 미배정" : "배정됨"; color: massRow.modelData.missing ? win.warningInk : win.accentText; font.pixelSize: 13 }
                                            }
                                            GridLayout {
                                                Layout.fillWidth: true; columns: 3; columnSpacing: 8
                                                Repeater {
                                                    model: massRow.modelData.slots.slice(0, 3)
                                                    delegate: ColumnLayout {
                                                        required property var modelData
                                                        Layout.fillWidth: true; spacing: 2
                                                        Hint { text: modelData.role }
                                                        RoleCell { Layout.fillWidth: true; entry: modelData }
                                                    }
                                                }
                                            }
                                            Button { visible: massRow.modelData.slots.length > 3; text: extras.visible ? "추가 독서 접기" : "추가 독서 펼치기"; flat: true; onClicked: extras.visible = !extras.visible }
                                            Flow {
                                                id: extras; visible: false; Layout.fillWidth: true; width: parent.width; spacing: 8
                                                Repeater {
                                                    model: massRow.modelData.slots.slice(3)
                                                    delegate: Column {
                                                        required property var modelData
                                                        Hint { text: modelData.role }
                                                        RoleCell { width: 180; entry: modelData }
                                                    }
                                                }
                                            }
                                            SoftButton { visible: massRow.modelData.duplicates && !massRow.modelData.exception; text: "중복 담당 예외 확인"; onClicked: {pending = {day: massRow.modelData.day}; duplicateReason.text = ""; duplicateDialog.open();} }
                                        }
                                    }
                                }
                                Hint { visible: !s.eventCount; text: "이번 달 미사 일정이 없어요. ‘미사 일정’에서 날짜를 준비해 주세요." }
                                Flow { Layout.fillWidth: true; width: parent.width; spacing: 8
                                    SoftButton { text: "공식 독서 자료 보기"; onClicked: win.act("readings") }
                                    SoftButton { visible: s.source === "google" || s.source === "public"; text: "구글 시트 열기"; onClicked: win.act("source") }
                                }
                            }
                        }
                        Card {
                            visible: (s.warnings || []).length > 0
                            Layout.fillWidth: true
                            ColumnLayout { anchors.fill: parent; spacing: 8
                                Heading { text: "확인이 필요한 내용" }
                                Repeater { model: s.warnings || []; delegate: Hint { required property string modelData; Layout.fillWidth: true; text: "• " + modelData } }
                            }
                        }
                        Card {
                            visible: (s.counts || []).length > 0
                            Layout.fillWidth: true
                            ColumnLayout { anchors.fill: parent; spacing: 10
                                Heading { text: "이번 달 담당 횟수" }
                                Flow { Layout.fillWidth: true; width: parent.width; spacing: 12
                                    Repeater { model: s.counts || []; delegate: Label { required property var modelData; text: modelData.name + "  " + modelData.count + "회"; color: win.ink; padding: 6 } }
                                }
                            }
                        }
                    }

                    ColumnLayout {
                        visible: win.page === 1; spacing: 14
                        Layout.fillWidth: true; Layout.leftMargin: 20; Layout.rightMargin: 20
                        RowLayout { Layout.fillWidth: true
                            Heading { Layout.fillWidth: true; text: "구성원과 봉사 자격" }
                            Primary { text: "구성원 추가"; onClicked: win.openMember(null) }
                        }
                        Hint { Layout.fillWidth: true; text: "가능한 역할에 체크해 주세요. 독서 자격은 모든 독서에 적용되며 변경 즉시 이 기기에 저장됩니다." }
                        Repeater {
                            model: s.members || []
                            delegate: Card {
                                id: person
                                required property var modelData
                                Layout.fillWidth: true; padding: 14
                                GridLayout {
                                    anchors.fill: parent; columns: content.innerWidth < 750 ? 2 : 4
                                    ColumnLayout { Layout.fillWidth: true
                                        Label { text: person.modelData.name; color: win.ink; font.weight: Font.DemiBold }
                                        Hint { text: person.modelData.baptism + (person.modelData.active ? "" : " · 비활동") }
                                    }
                                    CheckBox { text: "해설 가능"; checked: !!person.modelData.commentator; onClicked: win.act("save_member", {id: person.modelData.id, commentator: checked}) }
                                    CheckBox { text: "독서 가능"; checked: !!person.modelData.reader; onClicked: win.act("save_member", {id: person.modelData.id, reader: checked}) }
                                    SoftButton { text: "상세 설정"; onClicked: win.openMember(person.modelData) }
                                }
                            }
                        }
                        Hint { visible: !(s.members || []).length; text: "참석표를 가져오면 구성원 명단을 확인할 수 있어요. 직접 추가할 수도 있습니다." }
                    }

                    ColumnLayout {
                        visible: win.page === 2; spacing: 14
                        Layout.fillWidth: true; Layout.leftMargin: 20; Layout.rightMargin: 20
                        Heading { text: "이번 달 참석표" }
                        Hint { Layout.fillWidth: true; text: "원본 미사참석표와 같은 순서입니다. 전체명단과 행 위치가 달라도 이름으로 연결합니다." }
                        Hint {
                            Layout.fillWidth: true
                            visible: (s.attendanceMissingNames || []).length > 0
                            text: "전체명단에는 있지만 참석표 행이 없는 사람: " + (s.attendanceMissingNames || []).join(", ") + "\n필요하면 원본 참석표에 행을 추가하거나 구성원 상세 설정에서 연결 이름을 확인해 주세요."
                        }
                        Hint { Layout.fillWidth: true; text: "응답을 누르면 관리자가 대신 입력할 수 있어요. 변경은 이 기기의 배정에만 적용되고 구글 참석표는 그대로 유지됩니다." }
                        Card {
                            Layout.fillWidth: true
                            implicitHeight: 120 + (s.attendance || []).length * 58
                            Flickable {
                                anchors.fill: parent; clip: true
                                contentWidth: Math.max(width, 160 + (s.events || []).length * 148)
                                contentHeight: height
                                ScrollBar.horizontal: ScrollBar {}
                                Column {
                                    width: parent.contentWidth
                                    Row {
                                        Label { width: 160; height: 44; text: "구성원"; color: win.muted }
                                        Repeater { model: s.events || []; delegate: Label { required property var modelData; width: 148; height: 44; text: modelData.day.slice(5).replace("-", "/"); color: win.muted } }
                                    }
                                    Repeater {
                                        model: s.attendance || []
                                        delegate: Row {
                                            id: attendanceRow
                                            required property var modelData
                                            Label { width: 160; height: 58; verticalAlignment: Text.AlignVCenter; text: attendanceRow.modelData.name + (attendanceRow.modelData.active ? "" : " · 비활동"); color: win.ink; ToolTip.visible: hovered; ToolTip.text: "원본 " + attendanceRow.modelData.sourceRow + "행 · " + attendanceRow.modelData.sheetName }
                                            Repeater { model: attendanceRow.modelData.cells
                                                delegate: Button {
                                                    required property var modelData
                                                    width: 140; height: 44
                                                    text: (modelData.value || "미응답") + (modelData.override ? " · 대리" : "")
                                                    Accessible.name: attendanceRow.modelData.name + " " + modelData.day + " " + text
                                                    onClicked: {attending = modelData; attendanceDialog.open();}
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }

                    ColumnLayout {
                        visible: win.page === 3; spacing: 14
                        Layout.fillWidth: true; Layout.leftMargin: 20; Layout.rightMargin: 20
                        Heading { text: "미사 일정" }
                        Hint { Layout.fillWidth: true; text: "참석 응답을 받기 전, 공유시트의 날짜를 먼저 준비해 주세요. 추가 일정은 배정표를 올릴 때 새 행으로 기록합니다." }
                        Flow { Layout.fillWidth: true; width: parent.width; spacing: 8
                            Primary { text: "미사 추가"; enabled: !!s.hasData; onClicked: win.openEvent(null) }
                            SoftButton { text: "이번 달 주일 추가"; enabled: !!s.hasData; onClicked: win.act("add_sundays") }
                            SoftButton { text: "공유시트 열기"; onClicked: win.act("source") }
                        }
                        Repeater { model: s.events || []
                            delegate: Card {
                                id: eventRow
                                required property var modelData
                                Layout.fillWidth: true; padding: 14
                                RowLayout { anchors.fill: parent
                                    ColumnLayout { Layout.fillWidth: true
                                        Label { text: eventRow.modelData.day + "  " + eventRow.modelData.title; color: win.ink; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                                        Hint { text: "해설 1명 · 독서 " + eventRow.modelData.readers + "명" + (eventRow.modelData.added ? " · 추가 예정" : " · 기존 일정") }
                                    }
                                    SoftButton { text: "설정"; onClicked: win.openEvent(eventRow.modelData) }
                                    SoftButton { text: "배정 제외"; onClicked: {pending = eventRow.modelData; excludeDialog.open();} }
                                }
                            }
                        }
                        Card { Layout.fillWidth: true
                            ColumnLayout { anchors.fill: parent; spacing: 8
                                Heading { text: "기본 응답 기간" }
                                Hint { Layout.fillWidth: true; text: s.window || "" }
                                Hint { Layout.fillWidth: true; text: "마감 후 공유시트를 수정하지 못하도록 하는 권한 설정은 관리자가 직접 적용합니다. 제외한 일정은 같은 날짜를 추가해 다시 포함할 수 있습니다." }
                            }
                        }
                    }

                    ColumnLayout {
                        visible: win.page === 4; spacing: 16
                        Layout.fillWidth: true; Layout.leftMargin: 20; Layout.rightMargin: 20
                        Heading { text: "설정과 도움말" }
                        Card { Layout.fillWidth: true
                            ColumnLayout { anchors.fill: parent; spacing: 12
                                Heading { text: "Google 연결" }
                                Hint { Layout.fillWidth: true; text: "처음 한 번 설정하면 다음 실행부터 최신 참석표를 자동으로 가져옵니다. 구글 시트에 올리기는 직접 확인한 뒤 진행해요." }
                                Label { text: (s.hasClient ? "설정 파일 등록됨" : "1. Google 연결 설정 파일이 필요해요") + "  ·  " + (s.hasAccount ? "계정 연결됨" : "2. 관리자 계정을 연결해 주세요"); color: win.accentText; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                                Flow { Layout.fillWidth: true; width: parent.width; spacing: 8
                                    SoftButton { text: "연결 설정 파일 선택"; onClicked: win.act("credentials") }
                                    Primary { text: s.hasAccount ? "계정 다시 연결" : "Google 계정 연결"; enabled: !!s.hasClient; onClicked: win.act("authorize") }
                                    SoftButton { text: "참석표 가져오기"; enabled: !!s.hasAccount; onClicked: win.act("import_google") }
                                    SoftButton { text: "준비 방법 보기"; onClicked: win.act("help", {google: true}) }
                                    SoftButton { visible: !!s.hasAccount; text: "연결 해제"; onClicked: disconnectDialog.open() }
                                }
                                Hint { Layout.fillWidth: true; text: "연결 설정 파일 준비에는 Google Cloud의 초기 설정이 필요합니다. 파일 선택만으로 계정 승인이 완료되는 것은 아닙니다." }
                            }
                        }
                        Card { Layout.fillWidth: true
                            ColumnLayout { anchors.fill: parent; spacing: 10
                                Heading { text: "화면 모드" }
                                RowLayout { ComboBox { model: ["밝게", "어둡게", "Windows 설정 따르기"]; currentIndex: s.theme === "dark" ? 1 : s.theme === "system" ? 2 : 0; onActivated: win.act("settings", {theme: ["light", "dark", "system"][currentIndex]}) } }
                            }
                        }
                        Card { Layout.fillWidth: true
                            ColumnLayout { anchors.fill: parent; spacing: 10
                                Heading { text: "자료 보관" }
                                Hint { Layout.fillWidth: true; text: "자격과 초안은 자동 저장됩니다. 종료할 때 최근 백업을 만들고, 필요할 때 별도 백업도 보관할 수 있어요." }
                                Flow { Layout.fillWidth: true; width: parent.width; spacing: 8
                                    SoftButton { text: "지금 백업하기"; onClicked: win.act("backup") }
                                    SoftButton { text: "백업에서 복원"; onClicked: win.act("restore") }
                                    SoftButton { text: "백업 폴더 열기"; onClicked: win.act("folder") }
                                }
                            }
                        }
                        Card { Layout.fillWidth: true
                            ColumnLayout { anchors.fill: parent; spacing: 12
                                Button { text: advanced.visible ? "연결·연도 상세 설정 접기" : "연결·연도 상세 설정"; flat: true; onClicked: advanced.visible = !advanced.visible }
                                ColumnLayout { id: advanced; visible: false; Layout.fillWidth: true; spacing: 10
                                    Label { text: "구글 스프레드시트 주소"; color: win.ink }
                                    TextField { id: sheetUrl; Layout.fillWidth: true; text: s.sheetUrl || ""; selectByMouse: true; Accessible.name: "구글 스프레드시트 주소" }
                                    SoftButton { text: "주소 저장"; onClicked: win.act("settings", {sheetUrl: sheetUrl.text}) }
                                    Hint { Layout.fillWidth: true; text: "참석표의 날짜가 6/7처럼 연도 없이 표시되면, 첫 날짜 열이 속한 연도를 지정해 주세요. 배정 대상 월의 연도와는 별개입니다." }
                                    RowLayout {
                                        SpinBox { id: baseYear; from: 2020; to: 2100; value: s.baseYear || 2026; editable: true; Accessible.name: "참석표 첫 날짜의 연도" }
                                        SoftButton { text: "연도 적용"; onClicked: win.act("settings", {baseYear: baseYear.value}) }
                                    }
                                }
                            }
                        }
                        Card { Layout.fillWidth: true
                            ColumnLayout { anchors.fill: parent; spacing: 10
                                Button { text: historyArea.visible ? "변경 이력 접기" : "변경 이력 보기"; flat: true; onClicked: historyArea.visible = !historyArea.visible }
                                ColumnLayout { id: historyArea; visible: false; Layout.fillWidth: true; spacing: 10
                                    Repeater { model: s.history || []; delegate: ColumnLayout {
                                        required property var modelData
                                        Layout.fillWidth: true
                                        Label { Layout.fillWidth: true; text: modelData.action + " · " + modelData.time.slice(0, 19).replace("T", " "); color: win.ink; font.weight: Font.DemiBold; wrapMode: Text.WordWrap }
                                        Hint { Layout.fillWidth: true; text: modelData.summary }
                                    } }
                                }
                            }
                        }
                    }
                    Item { Layout.preferredHeight: 20 }
                }
            }
            Frame {
                Layout.fillWidth: true; padding: 12
                background: Rectangle { color: win.canvas; border.color: win.line }
                Label { width: parent.width; text: backend.busy ? backend.status : (s.notice || "변경 내용은 이 기기에 저장됩니다. 구글에 올리기는 확인 후 실행합니다."); color: win.muted; font.pixelSize: 13; wrapMode: Text.WordWrap }
            }
        }
    }

    Dialog {
        id: publicLinkDialog; anchors.centerIn: parent; modal: true
        width: Math.min(640, win.width - 40)
        title: "공개 스프레드시트 링크로 가져오기"
        standardButtons: Dialog.Cancel
        ColumnLayout { width: parent.width; spacing: 14
            Hint { Layout.fillWidth: true; text: "로그인 없이 열람과 다운로드가 가능한 Google 스프레드시트 링크를 붙여 넣으세요. 브라우저의 어느 탭 주소든 필요한 세 시트를 읽습니다." }
            RowLayout { Layout.fillWidth: true
                TextField { id: publicLinkInput; Layout.fillWidth: true; placeholderText: "Google 스프레드시트 공유 링크"; selectByMouse: true; Accessible.name: "공개 스프레드시트 링크" }
                SoftButton { text: "붙여넣기"; onClicked: publicLinkInput.paste() }
            }
            Hint { Layout.fillWidth: true; text: "공개 링크는 읽기 전용입니다. 배정 결과는 Excel로 저장할 수 있으며, 구글 자동 쓰기에는 계정 연결이 필요합니다." }
            Primary { text: "자료 가져오기"; enabled: publicLinkInput.text.trim().length > 0
                onClicked: {win.act("import_public", {url: publicLinkInput.text}); publicLinkDialog.close();}
            }
        }
    }
    Dialog {
        id: assignmentDialog
        anchors.centerIn: parent; modal: true
        width: Math.min(520, win.width - 40)
        title: (editing.day || "") + " · " + (editing.role || "담당자 선택")
        standardButtons: Dialog.Close
        ColumnLayout {
            width: parent.width; spacing: 14
            Label { Layout.fillWidth: true; text: editing.locked ? "기존 담당자: " + editing.current : "참석과 자격이 맞는 사람만 표시합니다."; color: win.ink; wrapMode: Text.WordWrap }
            Hint { visible: !!editing.locked; Layout.fillWidth: true; text: "이미 공개된 담당자는 이 화면에서 덮어쓰지 않아요. 구글 시트에서 수정하고 다시 가져와 주세요." }
            SoftButton { visible: !!editing.locked; text: "구글 시트 열기"; onClicked: win.act("source") }
            Hint { visible: !!editing.stale; Layout.fillWidth: true; text: "자료가 바뀌었습니다. 먼저 다시 배정한 뒤 수정해 주세요." }
            ComboBox { id: candidates; visible: !editing.locked; Layout.fillWidth: true
                model: [{name: "", label: "미배정으로 두기", duplicate: false}].concat(editing.candidates || [])
                textRole: "label"; valueRole: "name"
                Accessible.name: "담당자 후보"
            }
            Hint { visible: !editing.locked && !(editing.candidates || []).length; Layout.fillWidth: true; text: "선택할 사람이 없어요. 구성원 자격과 참석표를 확인해 주세요." }
            RowLayout { visible: !editing.locked && !(editing.candidates || []).length
                SoftButton { text: "구성원 확인"; onClicked: {assignmentDialog.close(); page = 1;} }
                SoftButton { text: "참석표 확인"; onClicked: {assignmentDialog.close(); page = 2;} }
            }
            TextArea { id: assignmentReason; visible: candidates.currentIndex > 0 && !!candidates.model[candidates.currentIndex].duplicate
                Layout.fillWidth: true; placeholderText: "중복 담당을 허용하는 이유"; wrapMode: TextEdit.Wrap
                Accessible.name: "중복 담당 예외 사유"
            }
            Primary { visible: !editing.locked; enabled: !editing.stale
                text: "초안에 저장"; onClicked: {act("save_assignment", {day: editing.day, role: editing.role, name: candidates.currentValue || "", reason: assignmentReason.text}); assignmentDialog.close();}
            }
        }
    }
    Dialog {
        id: previewDialog; anchors.centerIn: parent; modal: true
        width: Math.min(790, win.width - 48); height: Math.min(720, win.height - 48)
        title: reviewing.destination === "google" ? "구글에 올릴 내용을 확인해 주세요" : "Excel에 저장할 내용을 확인해 주세요"
        footer: DialogButtonBox {
            Button { text: "돌아가기"; onClicked: previewDialog.close() }
            Primary { text: reviewing.destination === "google" ? "이 내용으로 구글 시트에 올리기" : "새 Excel 복사본 저장"; onClicked: {previewDialog.close(); act(reviewing.destination === "google" ? "publish" : "export");} }
        }
        ScrollView {
            id: previewScroll
            anchors.fill: parent; contentWidth: availableWidth; clip: true
            ColumnLayout { width: previewScroll.availableWidth; spacing: 14
                Hint { Layout.fillWidth: true; text: "기존 담당자와 참석 응답, 성가 칸은 유지합니다. 아래의 새 담당자만 추가합니다." }
                Repeater { model: reviewing.rows || []; delegate: Frame {
                    required property var modelData
                    Layout.fillWidth: true; padding: 12
                    background: Rectangle { color: win.tint; radius: 8 }
                    Label { width: parent.width; text: modelData.day + "  " + modelData.role + "  →  " + modelData.name; wrapMode: Text.WordWrap; color: win.ink }
                } }
                Heading { visible: (reviewing.additions || []).length > 0; text: "함께 추가할 미사 일정" }
                Repeater { model: reviewing.additions || []; delegate: Hint { required property var modelData; Layout.fillWidth: true; text: modelData.day + " · " + modelData.title } }
                Heading { text: "미배정 " + (reviewing.missing || []).length + "자리" }
                Hint { Layout.fillWidth: true; text: "미배정 자리는 시트에서 빈칸으로 유지합니다. 인원을 확보한 뒤 다시 배정할 수 있어요." }
                Repeater { model: reviewing.missing || []; delegate: Hint { required property var modelData; Layout.fillWidth: true; text: modelData.day + " · " + modelData.role } }
            }
        }
    }
    Dialog { id: attendanceDialog; anchors.centerIn: parent; modal: true; title: (attending.name || "") + " · " + (attending.day || ""); standardButtons: Dialog.Cancel
        ColumnLayout { width: 380; spacing: 14
            Hint { Layout.fillWidth: true; text: "현재 시트 응답: " + (attending.original || "미응답") + "\n이 기기의 배정에만 적용합니다." }
            RowLayout {
                Primary { text: "참석"; onClicked: {act("attendance", {day: attending.day, id: attending.id, value: "참석"}); attendanceDialog.close();} }
                SoftButton { text: "불참"; onClicked: {act("attendance", {day: attending.day, id: attending.id, value: "불참"}); attendanceDialog.close();} }
            }
            SoftButton { text: "원래 시트 응답 사용"; onClicked: {act("attendance", {day: attending.day, id: attending.id, value: ""}); attendanceDialog.close();} }
        }
    }
    Dialog { id: memberDialog; anchors.centerIn: parent; modal: true; width: Math.min(540, win.width - 40); title: memberEditing.id ? "구성원 상세 설정" : "구성원 추가"; standardButtons: Dialog.Cancel
        ColumnLayout { width: parent.width; spacing: 10
            Label { text: "이름"; color: win.ink }
            TextField { id: memberName; Layout.fillWidth: true; placeholderText: "이름"; Accessible.name: "구성원 이름" }
            TextField { id: baptism; Layout.fillWidth: true; placeholderText: "세례명"; Accessible.name: "세례명" }
            CheckBox { id: memberCommentator; text: "해설 가능" }
            CheckBox { id: memberReader; text: "독서 가능" }
            CheckBox { id: memberActive; text: "활동 중인 구성원" }
            Hint { Layout.fillWidth: true; text: "아래 이름은 시트의 이름이 다를 때만 조정하세요. 비워 두면 이름을 사용합니다." }
            TextField { id: attendanceName; Layout.fillWidth: true; placeholderText: "참석표에 쓰인 이름"; Accessible.name: "참석표 연결 이름" }
            TextField { id: scheduleName; Layout.fillWidth: true; placeholderText: "편성표에 기록할 이름"; Accessible.name: "편성표 출력 이름" }
            Primary { text: "구성원 저장"; enabled: memberName.text.trim().length > 0
                onClicked: {act("save_member", {id: memberEditing.id || 0, name: memberName.text, baptism: baptism.text, attendance_name: attendanceName.text, schedule_name: scheduleName.text, commentator: memberCommentator.checked, reader: memberReader.checked, active: memberActive.checked}); memberDialog.close();}
            }
        }
    }
    Dialog { id: eventDialog; anchors.centerIn: parent; modal: true; width: Math.min(520, win.width - 40); title: "미사 일정 설정"; standardButtons: Dialog.Cancel
        ColumnLayout { width: parent.width; spacing: 12
            Label { text: "미사 날짜"; color: win.ink }
            RowLayout { Layout.fillWidth: true
                TextField { id: eventDate; Layout.fillWidth: true; readOnly: true; Accessible.name: "미사 날짜" }
                SoftButton { text: "달력에서 선택"; enabled: !eventEditing.day || !!eventEditing.added; onClicked: {calendarYear = s.year; calendarMonth = s.month - 1; datePopup.open();} }
            }
            TextField { id: eventTitle; Layout.fillWidth: true; placeholderText: "미사 또는 전례 이름"; enabled: !eventEditing.day || !!eventEditing.added; Accessible.name: "미사 이름" }
            Hint { visible: !!eventEditing.day && !eventEditing.added; Layout.fillWidth: true; text: "기존 날짜·이름을 정정하려면 공유시트에서 수정한 뒤 다시 가져와 주세요." }
            RowLayout { Label { text: "독서 담당자"; color: win.ink } ComboBox { id: readerCount; model: ["0명", "1명", "2명", "3명", "4명", "5명", "6명", "7명", "8명", "9명"]; Accessible.name: "독서 담당자 수" } }
            Hint { Layout.fillWidth: true; text: "해설은 1명입니다. 참석 응답을 받을 날짜는 공유 참석표에도 준비해 주세요." }
            Primary { text: "일정 저장"; onClicked: {act("save_event", {day: eventDate.text, title: eventTitle.text, readers: readerCount.currentIndex}); eventDialog.close();} }
        }
    }
    Popup { id: datePopup; anchors.centerIn: parent; modal: true; padding: 16
        ColumnLayout { width: 340
            RowLayout { Layout.fillWidth: true
                ToolButton { text: "‹"; onClicked: {if (calendarMonth === 0) {calendarMonth = 11; calendarYear--;} else calendarMonth--;} }
                Label { Layout.fillWidth: true; text: calendarYear + "년 " + (calendarMonth + 1) + "월"; horizontalAlignment: Text.AlignHCenter; color: win.ink }
                ToolButton { text: "›"; onClicked: {if (calendarMonth === 11) {calendarMonth = 0; calendarYear++;} else calendarMonth++;} }
            }
            DayOfWeekRow { Layout.fillWidth: true; locale: Qt.locale("ko_KR") }
            MonthGrid { Layout.fillWidth: true; Layout.preferredHeight: 260; month: calendarMonth; year: calendarYear; locale: Qt.locale("ko_KR"); onClicked: function(date) {eventDate.text = Qt.formatDate(date, "yyyy-MM-dd"); datePopup.close();} }
        }
    }
    Dialog { id: monthDialog; anchors.centerIn: parent; modal: true; title: "배정할 월 선택"; standardButtons: Dialog.Cancel
        ColumnLayout { spacing: 14
            RowLayout {
                ComboBox { id: yearSelect; model: Array.from({length: 81}, function(_, i) { return (2020 + i) + "년"; }); Accessible.name: "배정 연도" }
                ComboBox { id: monthSelect; model: ["1월", "2월", "3월", "4월", "5월", "6월", "7월", "8월", "9월", "10월", "11월", "12월"]; Accessible.name: "배정 월" }
            }
            Primary { text: "이달 보기"; onClicked: {act("month", {year: yearSelect.currentIndex + 2020, month: monthSelect.currentIndex + 1}); monthDialog.close();} }
        }
    }
    Dialog { id: regenerateDialog; anchors.centerIn: parent; modal: true; title: "초안을 다시 계산할까요?"; standardButtons: Dialog.Cancel
        ColumnLayout { width: 420; spacing: 14
            Hint { Layout.fillWidth: true; text: "직접 수정한 초안의 담당자가 달라질 수 있어요. 구글에 이미 있는 담당자는 유지합니다. 계산 후 ‘되돌리기’로 직전 초안을 복원할 수 있습니다." }
            Primary { text: "다시 배정하기"; onClicked: {act("generate", {confirmed: true}); regenerateDialog.close();} }
        }
    }
    Dialog { id: duplicateDialog; anchors.centerIn: parent; modal: true; title: "중복 담당 예외 확인"; standardButtons: Dialog.Cancel
        ColumnLayout { width: 420; spacing: 14
            Hint { Layout.fillWidth: true; text: (pending.day || "") + " 미사에서 같은 사람이 여러 역할을 맡는 이유를 남겨 주세요." }
            TextArea { id: duplicateReason; Layout.fillWidth: true; placeholderText: "예외 사유"; wrapMode: TextEdit.Wrap }
            Primary { text: "예외 승인"; enabled: duplicateReason.text.trim().length > 0; onClicked: {act("approve_duplicate", {day: pending.day, reason: duplicateReason.text}); duplicateDialog.close();} }
        }
    }
    Dialog { id: excludeDialog; anchors.centerIn: parent; modal: true; title: "이 날짜를 배정에서 제외할까요?"; standardButtons: Dialog.Cancel
        ColumnLayout { width: 420; spacing: 14
            Hint { Layout.fillWidth: true; text: "구글 시트의 행은 삭제하지 않습니다. 다시 포함하려면 같은 날짜를 추가하세요." }
            Primary { text: "배정에서 제외"; onClicked: {act("save_event", {day: pending.day, title: pending.title, readers: pending.readers, exclude: true}); excludeDialog.close();} }
        }
    }
    Dialog { id: credentialsDialog; anchors.centerIn: parent; modal: true; title: "Google 연결 설정을 등록할까요?"; standardButtons: Dialog.Cancel
        ColumnLayout { width: 420; spacing: 14
            Hint { Layout.fillWidth: true; text: "현재 연결 설정을 교체합니다. 등록 후 관리자 Google 계정을 다시 연결해 주세요." }
            Primary { text: "설정 등록"; onClicked: {act("install_credentials", pending); credentialsDialog.close();} }
        }
    }
    Dialog { id: restoreDialog; anchors.centerIn: parent; modal: true; title: "백업 자료로 돌아갈까요?"; standardButtons: Dialog.Cancel
        ColumnLayout { width: 420; spacing: 14
            Hint { Layout.fillWidth: true; text: "현재 자료를 먼저 백업한 뒤 선택한 백업을 복원합니다. 구글 시트는 수정하지 않습니다." }
            Primary { text: "백업 복원"; onClicked: {act("restore_confirmed", pending); restoreDialog.close();} }
        }
    }
    Dialog { id: disconnectDialog; anchors.centerIn: parent; modal: true; title: "이 기기의 Google 연결을 해제할까요?"; standardButtons: Dialog.Cancel
        Primary { text: "연결 해제"; onClicked: {act("disconnect"); disconnectDialog.close();} }
    }
    Dialog { id: errorDialog; anchors.centerIn: parent; modal: true; width: Math.min(550, win.width - 40); title: errorTitle; standardButtons: Dialog.Close
        ColumnLayout { width: parent.width; spacing: 12
            Hint { Layout.fillWidth: true; text: "아래 안내를 확인하고 다시 시도해 주세요. Google 연결이 어려우면 Excel 파일로 작업할 수 있습니다." }
            Label { Layout.fillWidth: true; text: errorDetail; color: win.ink; wrapMode: Text.WrapAnywhere }
            RowLayout { SoftButton { text: "Excel 열기"; onClicked: {errorDialog.close(); act("open_excel");} } SoftButton { text: "연결 설정 보기"; onClicked: {errorDialog.close(); page = 4;} } }
        }
    }
    Connections {
        target: backend
        function onPageRequested(index) {win.page = index;}
        function onErrorRaised(title, detail) {win.errorTitle = title; win.errorDetail = detail; errorDialog.open();}
        function onDialogRequested(kind, data) {
            if (kind === "public_link") {publicLinkInput.text = data.url || ""; publicLinkDialog.open();}
            else if (kind === "assignment") {
                win.editing = data; assignmentReason.text = ""; candidates.currentIndex = 0;
                for (let i = 0; i < candidates.model.length; i++) if (candidates.model[i].name === data.current) candidates.currentIndex = i;
                assignmentDialog.open();
            } else if (kind === "preview") {win.reviewing = data; previewDialog.open();}
            else if (kind === "regenerate") regenerateDialog.open();
            else if (kind === "credentials") {win.pending = data; credentialsDialog.open();}
            else if (kind === "restore") {win.pending = data; restoreDialog.open();}
        }
    }
}
