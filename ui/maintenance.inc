// Only the isolated offscreen runner can provide sample checks or intercept a choice.
#ifdef K4_WINLINK_MAINT_TEST
Obj maintenanceSample;
QString maintenanceChoice;
#endif
void maintenance(bool remove,QList<QPushButton*> navigation){
    auto owner=page;
    auto paragraph=[&](QString s,QString role=QString()){
        auto l=label(body,s,role);l->setWordWrap(true);return l;
    };
    auto version=paragraph("Checking Winlink…","note");
    paragraph(remove?
        "Permanently deletes all Winlink mail, attachments, logs, contacts, saved logins, settings and calibration on this K4. Export anything you need first.":
        "Place the original K4-Winlink-Install.zip at the top level of a FAT32 drive. Insert it in the front USB port and leave it connected. Do not unzip it.");
    paragraph(remove?
        "USB exports, the K4 remote password and other apps stay in place.":
        "Mail, logs, saved logins, settings and calibration are preserved. Only signed, newer releases can be installed.","dim");
    auto notice=paragraph("","gold");
    PanelCheckBox *account=nullptr;
    QLabel *reason=nullptr;
    if(remove){
        account=new PanelCheckBox("Remove k4user");
        account->setObjectName("removeK4User");
        account->setEnabled(false);
        account->setStyleSheet("QCheckBox:disabled {color:#acc1d1;}");
        body->addWidget(account);
        reason=paragraph("Keep the shared account unless it is unused.","dim");
    }
    auto detail=paragraph("");
    body->addStretch();
    auto row=line(body);
    auto retry=button(row,"Check Again",[=]{setup(remove?Uninstall:Update);});
    retry->setEnabled(false);
    auto keep=button(row,"",{},"danger");
    auto drop=button(row,"Remove Fn Row",{},"danger");
    keep->hide();drop->hide();
    row->addStretch();
    auto cancel=button(row,"Cancel",[this]{leaveSetup();});
    auto action=button(row,remove?"Yes, Uninstall Winlink":"Install Update",{},remove?"danger":"primary");
    action->setEnabled(false);
    cancel->setFocus();
    auto checked=[=](Obj reply){
        if(owner!=page)return;
        retry->setEnabled(true);
        QString current=str(reply,"current"),token=str(reply,"token");
        version->setText(current.isEmpty()?"Check unavailable":"Installed   "+current);
        if(!str(reply,"error").isEmpty() || current.isEmpty() ||
           !QRegularExpression("^[a-f0-9]{64}$").match(token).hasMatch() ||
           (remove?!reply["shared"].isBool():(str(reply,"version").isEmpty() || !reply["restart"].isBool()))){
            notice->setText(str(reply,"error").isEmpty()?"Could not check Winlink. Try again.":str(reply,"error"));
            return;
        }
        bool shared=reply["shared"].toBool();
        QString accountToken=str(reply,"accountToken");
        if(remove){
            notice->setText(shared?"Only the Winlink custom Fn button will be removed. Other apps keep their buttons.":
                "Winlink is the only custom Fn button. You can keep or remove the custom Fn row.");
            bool available=!shared && str(reply,"accountReason").isEmpty() &&
                QRegularExpression("^[a-f0-9]{64}$").match(accountToken).hasMatch() && accountToken!=token;
            account->setEnabled(available);
            reason->setText(available?"Optional. Also delete the unused Linux service account and its private group.":
                str(reply,"accountReason").isEmpty()?"The account is shared or could not be checked. It will be kept.":
                str(reply,"accountReason"));
            detail->setText("Remove the USB drive. Close Winlink on the other display. Both displays will restart.");
        }else{
            version->setText("Installed   "+current+"       USB   "+str(reply,"version"));
            notice->setText("Signature verified. Close Winlink on the other display before installing.");
            detail->setText(reply["restart"].toBool()?"Both displays will restart. Leave the K4 powered on.":
                "Reopen Winlink after the update. Leave the K4 powered on.");
        }
        auto apply=[=](QString op){
            if(busy || page!=owner)return;
            bool erase=account && account->isChecked();
            if(erase){
                if(shared || accountToken.isEmpty() || (op!="keep" && op!="remove"))return;
                op+="-row-delete-user";
            }
#ifdef K4_WINLINK_MAINT_TEST
            maintenanceChoice=op;
#elif defined(Q_OS_LINUX)
            if(geteuid()!=0){notice->setText("Use the K4 display or the SystemRescue installer.");return;}
            busy=true;
            for(auto b:navigation)b->setEnabled(false);
            for(auto b:{retry,cancel,action,keep,drop})b->setEnabled(false);
            notice->setText("Checking the idle K4 and applying your choice. Leave the K4 powered on.");
            stopForecast();
            // Release the panel lock before the independent, one-shot transaction.
            // Don't resume the old mailbox after either result.
            auto done=[=](QString result){
                busy=false;
                info(result,[this]{close();});
            };
            if(!db.worker){done("Mailbox unavailable. Reopen Winlink.");return;}
            db.worker->closeWriteChannel();
            if(db.worker->state()!=QProcess::NotRunning && !db.worker->waitForFinished(3000)){
                done("Mailbox still busy. Close Winlink and retry.");return;
            }
            auto job=new QProcess(owner);
            QProcessEnvironment env;
            env.insert("PATH","/usr/bin:/bin");
            job->setProcessEnvironment(env);
            connect(job,&QProcess::errorOccurred,owner,[=](QProcess::ProcessError err){
                if(err==QProcess::FailedToStart)done("Could not start maintenance. Check the K4.");
            });
            connect(job,qOverload<int,QProcess::ExitStatus>(&QProcess::finished),owner,[=](int code,QProcess::ExitStatus how){
                auto report=QJsonDocument::fromJson(job->readAllStandardOutput()).object();
                auto error=str(report,"error");
                if(code==0 && how==QProcess::NormalExit && report["success"].toBool())
                    done(erase?"Winlink and k4user removed.":remove?"Winlink removed.":"Update complete. Reopen Winlink.");
                else done(error.isEmpty()?"Maintenance could not be verified. Check Winlink before retrying.":error);
            });
            job->start("/usr/bin/systemd-run",{"--quiet","--wait","--pipe","--unit=k4-pat-maintenance",
                       "--property=NoNewPrivileges=yes","--property=UMask=0077","--property=LimitCORE=0",
                       "/usr/bin/python3","-I","-B","/opt/k4-pat/winlink_admin.py","apply",op,erase?accountToken:token});
#else
            notice->setText("Use the K4 display.");
#endif
        };
        action->setEnabled(true);
        connect(action,&QPushButton::clicked,owner,[=]{
            if(!remove){apply("update");return;}
            action->hide();retry->hide();
            account->setEnabled(false);
            reason->setText(account->isChecked()?"You selected permanent removal of k4user and its private group.":
                                                "The k4user account will be kept.");
            if(account->isChecked())reason->setStyleSheet("color:#ffbfba;font-weight:bold;");
            detail->setText(shared?"Permanently remove Winlink and all its local data?":
                "Remove the custom Fn row too? Either choice below permanently deletes Winlink and its local data.");
            keep->setText(shared?"Remove Winlink":"Keep Fn Row");
            keep->show();drop->setVisible(!shared);
            cancel->setFocus();
        });
        connect(keep,&QPushButton::clicked,owner,[=]{apply("keep");});
        connect(drop,&QPushButton::clicked,owner,[=]{apply("remove");});
    };
#ifdef K4_WINLINK_MAINT_TEST
    checked(maintenanceSample);
#else
    auto check=new QProcess(owner);
    connect(check,&QProcess::errorOccurred,owner,[=](QProcess::ProcessError err){
        if(err==QProcess::FailedToStart)checked({});
    });
    connect(check,qOverload<int,QProcess::ExitStatus>(&QProcess::finished),owner,[=](int code,QProcess::ExitStatus how){
        auto result=QJsonDocument::fromJson(check->readAllStandardOutput()).object();
        if((code || how!=QProcess::NormalExit) && !result.contains("error"))result={};
        checked(result);
    });
    QTimer::singleShot(45000,check,[=]{if(check->state()!=QProcess::NotRunning)check->kill();});
    startWorker(check,"/usr/bin/python3",{"-I","-B","/opt/k4-pat/winlink_admin.py",remove?"uninstall":"update"});
#endif
}
