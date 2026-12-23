// QuizArena: test -> build -> push to Docker Hub -> deploy to Azure AKS.
// Jenkins credentials (Manage Jenkins > Credentials):
//   dockerhub        Username with password: Docker Hub user + access token
//   aks-kubeconfig   Secret file: the aks-kubeconfig file from infra/azure-setup.sh
pipeline {
    agent any

    triggers {
        githubPush()             // GitHub webhook
        pollSCM('H/5 * * * *')   // fallback if a webhook is missed
    }

    options {
        timestamps()
        disableConcurrentBuilds()
        timeout(time: 30, unit: 'MINUTES')
        buildDiscarder(logRotator(numToKeepStr: '20'))
    }

    environment {
        COMPOSE_PROJECT_NAME = "quizarena-ci-${BUILD_NUMBER}"
        COMPOSE_FILE = 'docker-compose.yml:docker-compose.test.yml'
    }

    stages {
        stage('Prepare') {
            steps {
                script {
                    env.IMAGE_TAG = "${env.BUILD_NUMBER}-${env.GIT_COMMIT.take(7)}"   // e.g. 12-a1b2c3d
                    currentBuild.displayName = "#${env.IMAGE_TAG}"
                    // Throwaway values for the test containers of this build.
                    env.POSTGRES_PASSWORD = sh(script: 'openssl rand -hex 16', returnStdout: true).trim()
                    env.ADMIN_KEY = sh(script: 'openssl rand -hex 16', returnStdout: true).trim()
                }
            }
        }

        stage('Test') {
            steps {
                // Unit and API tests against real PostgreSQL and Redis. A failure stops the build.
                sh 'docker compose run --build --name quizarena-tests-$IMAGE_TAG tests'
            }
            post {
                always {
                    sh '''
                        docker cp quizarena-tests-$IMAGE_TAG:/tmp/results.xml results.xml || true
                        docker rm -f quizarena-tests-$IMAGE_TAG || true
                        docker compose down --volumes --remove-orphans
                    '''
                    junit testResults: 'results.xml', allowEmptyResults: true
                }
            }
        }

        stage('Build image') {
            steps {
                sh 'docker build --target runtime -t quizarena:$IMAGE_TAG .'
            }
        }

        stage('Push to Docker Hub') {
            when { expression { env.GIT_BRANCH in ['main', 'origin/main'] } }
            steps {
                withCredentials([usernamePassword(credentialsId: 'dockerhub',
                        usernameVariable: 'DOCKERHUB_USER', passwordVariable: 'DOCKERHUB_TOKEN')]) {
                    sh '''
                        export DOCKER_CONFIG=$(mktemp -d)
                        trap 'rm -rf "$DOCKER_CONFIG"' EXIT
                        echo "$DOCKERHUB_TOKEN" | docker login -u "$DOCKERHUB_USER" --password-stdin
                        docker tag quizarena:$IMAGE_TAG $DOCKERHUB_USER/quizarena:$IMAGE_TAG
                        docker push $DOCKERHUB_USER/quizarena:$IMAGE_TAG
                    '''
                }
            }
        }

        stage('Deploy to AKS') {
            when { expression { env.GIT_BRANCH in ['main', 'origin/main'] } }
            steps {
                withCredentials([
                    usernamePassword(credentialsId: 'dockerhub',
                        usernameVariable: 'DOCKERHUB_USER', passwordVariable: 'DOCKERHUB_TOKEN'),
                    file(credentialsId: 'aks-kubeconfig', variable: 'KUBECONFIG')
                ]) {
                    sh '''
                        kubectl kustomize k8s \
                          | sed -e "s|__IMAGE__|$DOCKERHUB_USER/quizarena:$IMAGE_TAG|g" -e "s|__VERSION__|$IMAGE_TAG|g" \
                          | kubectl apply -f -
                        # Rolling update: wait for it, and go back to the old version if it fails.
                        if ! kubectl -n quizarena rollout status deployment/quizarena --timeout=300s; then
                            kubectl -n quizarena get pods
                            kubectl -n quizarena rollout undo deployment/quizarena || true
                            exit 1
                        fi
                        kubectl -n quizarena get service quizarena
                    '''
                }
            }
        }
    }

    post {
        always {
            sh '''
                docker images --format '{{.Repository}}:{{.Tag}}' | grep "quizarena:$IMAGE_TAG$" | xargs -r docker rmi || true
                docker rmi quizarena-ci-$BUILD_NUMBER-tests || true
                docker image prune -f
            '''
        }
        success { echo "Version ${env.IMAGE_TAG} is live." }
        failure { echo 'Stopped. The version that was running before is still live.' }
    }
}
