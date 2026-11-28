pipeline {
    agent any

    options {
        disableConcurrentBuilds()
        skipDefaultCheckout(true)
    }

    stages {
        stage('Checkout') {
            steps {
                checkout scm
                sh 'git log -1 --oneline'
            }
        }

        stage('Check source') {
            steps {
                sh '''
                    test -f app/main.py
                    test -f app/ai.py
                    test -f requirements.txt
                    test -f .env.example
                '''
            }
        }
    }

    post {
        success {
            echo '代码拉取和文件检查通过'
        }
        failure {
            echo '请查看失败阶段的控制台输出'
        }
    }
}
