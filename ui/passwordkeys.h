#pragma once
#include <QtWidgets>
#include <array>

// Standalone copy of the keyboard from Ft8PasswordPage and its setup styles.
// Binding the field directly preserves its cursor and selection across taps.
class PasswordKeys final : public QWidget
{
    QLineEdit *password;
    std::array<QPushButton *,40> keys{};
    QPushButton *caps,*symbols;
public:
    explicit PasswordKeys(QLineEdit *field) : password(field)
    {
        setObjectName("k4PasswordKeys");
        setMinimumHeight(5*42+4*6);
        setStyleSheet(
            "#k4PasswordKeys QPushButton {font:bold 17px sans-serif;color:#e4edf3;background:#1a2938;"
            "border:1px solid #3a5368;border-radius:5px;padding:5px 9px;min-height:30px;}"
            "#k4PasswordKeys QPushButton:checked {background:#22536c;border-color:#79dccc;}"
            "#k4PasswordKeys QPushButton:pressed {background:#315b73;}"
            "#k4PasswordKeys QPushButton:disabled {color:#8493a1;background:#141d27;}");
        auto *rows = new QVBoxLayout(this);
        rows->setContentsMargins(0,0,0,0);
        rows->setSpacing(6);
        for (int row=0; row<4; ++row) {
            auto *line = new QHBoxLayout;
            line->setSpacing(5);
            for (int col=0; col<10; ++col) {
                const int index = row*10+col;
                auto *key = keys[index] = button("","k4PasswordKey"+QString::number(index));
                line->addWidget(key,1);
                connect(key,&QPushButton::clicked,this,[this,key] {
                    password->insert(key->property("character").toString());
                });
            }
            rows->addLayout(line);
        }
        auto *special = new QHBoxLayout;
        special->setSpacing(5);
        caps = button("Caps","k4PasswordCaps");
        caps->setCheckable(true);
        symbols = button("Symbols","k4PasswordSymbols");
        symbols->setCheckable(true);
        auto *space = button("Space","k4PasswordSpace");
        auto *erase = button("Backspace","k4PasswordErase");
        erase->setAutoRepeat(true);
        special->addWidget(caps,2);
        special->addWidget(symbols,2);
        special->addWidget(space,4);
        special->addWidget(erase,3);
        rows->addLayout(special);
        connect(caps,&QPushButton::toggled,this,[this] { showKeys(); });
        connect(symbols,&QPushButton::toggled,this,[this] { showKeys(); });
        connect(space,&QPushButton::clicked,this,[this] { password->insert(" "); });
        connect(erase,&QPushButton::clicked,password,&QLineEdit::backspace);
        showKeys();

    }

private:
    QPushButton *button(const QString &text,const QString &name)
    {
        auto *b = new QPushButton(text,this);
        b->setObjectName(name);
        b->setFocusPolicy(Qt::NoFocus);
        return b;
    }

    void showKeys()
    {
        const bool punctuation = symbols->isChecked();
        const QStringList rows = punctuation
            ? QStringList{"`~!@#$%^","&*()_-+=","[]{}|\\:;","'\",.<>/?"}
            : QStringList{"1234567890","qwertyuiop","asdfghjkl/","zxcvbnm.-_"};
        caps->setEnabled(!punctuation);
        symbols->setText(punctuation ? "Letters" : "Symbols");
        for (int i=0; i<40; ++i) {
            auto *key = keys[i];
            const auto row = rows.at(i/10);
            key->setVisible(i%10 < row.size());
            if (i%10 >= row.size()) continue;
            QString ch(row.at(i%10));
            if (caps->isChecked()) ch=ch.toUpper();
            key->setProperty("character",ch);
            key->setText(ch=="&" ? "&&" : ch);
        }
    }

};
